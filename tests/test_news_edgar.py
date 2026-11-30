from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError

import pytest

from app.news.contracts import Channel, EvidenceBundleV1, SourceConfig, Window
from app.news.edgar import BASE, EdgarClient, EdgarError, portfolio_ciks
from app.news.ingestion import ingest
from app.news.sources import EDGAR_KEY
from app.news.store import NewsStore

from test_investing_acceptance import demo
from test_news_worker import body, fixed_news_clock, submit, workspace


MSFT, NVIDIA = "0000789019", "0001045810"
MSFT_FILE, NVIDIA_FILE = f"CIK{MSFT}.json", f"CIK{NVIDIA}.json"
NOW = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)
WINDOW = Window(start=NOW - timedelta(days=7), end=NOW)
FIXTURE = Path(__file__).parent / "fixtures" / "edgar_submissions_demo.json"
CONTACT = "operador@example.test"


class MemoryResponse(BytesIO):
    def __init__(self, url, data):
        super().__init__(json.dumps(data).encode())
        self.url = url

    def geturl(self):
        return self.url


class Transport:
    def __init__(self):
        self.files = json.loads(FIXTURE.read_bytes())
        self.calls = []
        self.errors = []
        self.redirect = None
        self.elapsed = 0.0
        self.waits = []

    def __call__(self, request, timeout):
        assert timeout == 3.0
        assert request.get_header("User-agent") == f"Finance-Intelligence-Automation {CONTACT}"
        assert request.full_url.startswith(BASE)
        name = request.full_url.removeprefix(BASE)
        self.calls.append((name, self.elapsed))
        if self.errors:
            code, headers = self.errors.pop(0)
            raise HTTPError(request.full_url, code, "simulated", headers, BytesIO())
        payload = self.files[name]
        if isinstance(payload, Exception):
            raise payload
        return MemoryResponse(self.redirect or request.full_url, payload)

    def pause(self, elapsed):
        self.waits.append(elapsed)
        self.elapsed += elapsed

    def client(self):
        return EdgarClient(CONTACT, self, pause=self.pause, timer=lambda: self.elapsed, clock=lambda: NOW)


def config(*forms, enabled=True):
    return SourceConfig(version=1, channels=(Channel(
        source_id=EDGAR_KEY[0], section=EDGAR_KEY[1], enabled=enabled, content_types=forms,
    ),))


@pytest.fixture
def store(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("La prueba EDGAR intentó abrir una conexión externa")

    monkeypatch.setattr("socket.socket.connect", forbidden)
    monkeypatch.setattr("socket.socket.connect_ex", forbidden)
    result = NewsStore(str(tmp_path / "edgar.sqlite3"))
    result.initialize()
    return result


def collect(store, transport, prefs, ciks, *, edgar=True):
    return ingest(store, prefs, WINDOW, lambda: NOW, manual=False, edgar_ciks=ciks,
                  edgar=transport.client() if edgar else None)


def test_disabled_and_worker_without_live_permission_do_not_connect(store, monkeypatch):
    transport = Transport()
    monkeypatch.delenv("ENABLE_LIVE_EDGAR", raising=False)
    assert collect(store, transport, config(enabled=False), (MSFT, NVIDIA)).coverage[0].status == "disabled"
    assert collect(store, transport, config("8-K"), ()).coverage[0].status == "empty"
    result = collect(store, transport, config("8-K"), (MSFT,), edgar=False)
    assert "desactivado" in result.coverage[0].error and transport.calls == []
    monkeypatch.setenv("ENABLE_LIVE_EDGAR", "1")
    monkeypatch.delenv("EDGAR_CONTACT", raising=False)
    result = collect(store, transport, config("8-K"), (MSFT,), edgar=False)
    assert "contacto autorizado" in result.coverage[0].error
    assert store.cursor(EDGAR_KEY, MSFT) is None


def test_cik_cursor_form_filter_and_deduplication(store):
    transport = Transport()
    prefs = config("8-K", "8-K/A", "10-Q")
    first = collect(store, transport, prefs, (MSFT,))
    assert [name for name, _ in transport.calls] == [MSFT_FILE]
    assert {doc.content_type for doc in first.documents} == {"8-K", "8-K/A"}
    assert store.cursor(EDGAR_KEY, MSFT) == NOW.isoformat() and store.cursor(EDGAR_KEY, NVIDIA) is None
    result = collect(store, transport, prefs, (MSFT, NVIDIA))
    assert [name for name, _ in transport.calls] == [MSFT_FILE, MSFT_FILE, NVIDIA_FILE]
    assert transport.calls[-1][1] >= 0.25
    assert len(result.documents) == len(store.documents(EDGAR_KEY)) == 3
    assert {row.partition for row in result.coverage} == {MSFT, NVIDIA}
    assert store.cursor(EDGAR_KEY, NVIDIA) == NOW.isoformat()
    nvidia = next(doc for doc in result.documents if doc.partition == NVIDIA)
    assert nvidia.published_at == datetime(2026, 11, 25, 5, tzinfo=timezone.utc)
    assert nvidia.captured_at == NOW
    assert all(doc.origin == "external" and doc.local_ref is None for doc in result.documents)
    assert all(field.name in {"title", "cik", "filingDate", "acceptanceDateTime", "form", "accessionNumber"}
               for doc in result.documents for field in doc.fields)
    assert str(nvidia.canonical_url) == (
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000221/0001045810-26-000221-index.htm"
    )


@pytest.mark.parametrize("header", ["1", format_datetime(NOW + timedelta(seconds=1), usegmt=True)])
def test_http_429_respects_retry_after(header):
    transport = Transport()
    transport.errors = [(429, {"Retry-After": header})]
    assert transport.client().fetch(MSFT, MSFT_FILE)["cik"] == MSFT
    assert transport.calls == [(MSFT_FILE, 0), (MSFT_FILE, 1)]


def test_long_cooldown_and_redirect_never_send_extra_requests():
    transport = Transport()
    transport.errors = [(429, {"Retry-After": "120"})]
    client = transport.client()
    with pytest.raises(EdgarError, match="429"):
        client.fetch(MSFT, MSFT_FILE)
    with pytest.raises(EdgarError, match="aplazar"):
        client.fetch(NVIDIA, NVIDIA_FILE)
    assert transport.calls == [(MSFT_FILE, 0)]
    transport.redirect = "https://example.test/"
    with pytest.raises(EdgarError, match="Redirección"):
        transport.client().fetch(MSFT, MSFT_FILE)
    with pytest.raises(EdgarError, match="Destino"):
        transport.client().fetch(MSFT, "../elsewhere.json")
    assert len(transport.calls) == 2


def test_official_archive_page_and_atomic_failure(store):
    transport = Transport()
    root = transport.files[MSFT_FILE]["filings"]
    archive = f"CIK{MSFT}-submissions-001.json"
    root["files"] = [{"name": archive, "filingFrom": "2026-11-24", "filingTo": "2026-11-25"}]
    transport.files[archive] = OSError("simulated")
    broken = collect(store, transport, config("8-K"), (MSFT,))
    assert broken.coverage[0].status == "failed" and broken.coverage[0].received == 2
    assert store.documents(EDGAR_KEY) == () and store.cursor(EDGAR_KEY, MSFT) is None
    transport.files[archive] = deepcopy(root["recent"])
    successful = collect(store, transport, config("8-K"), (MSFT,))
    assert successful.coverage[0].received == 4 and len(successful.documents) == 1


def test_worker_seals_official_only_for_successful_cik_and_recovers_other_window(workspace):
    client, _, time, selected, store, jobs = workspace
    payload = config("8-K", "8-K/A", "10-Q").model_dump(mode="json")
    saved = client.put("/api/sources/config", json=payload).raise_for_status().json()
    request = body(selected, mode="since_last_success", version=saved["version"], k=5)
    transport = Transport()
    broken = deepcopy(transport.files[NVIDIA_FILE])
    broken["filings"]["recent"]["filingDate"] = []
    transport.files[NVIDIA_FILE] = broken
    first = submit(client, request, "edgar-partial")
    assert jobs.process_one(edgar=transport.client()) == first
    result = jobs.get(first)
    assert result["outcome"] == "partial"
    bundle = EvidenceBundleV1.model_validate(result["evidence"])
    assert portfolio_ciks(bundle.portfolio) == (MSFT, NVIDIA)
    assert [(row.partition, row.status) for row in bundle.coverage] == [(MSFT, "ok"), (NVIDIA, "failed")]
    assert len(bundle.cards) == 2
    assert {link.evidence.field for card in bundle.cards for link in card.relations} == {"cik"}
    assert store.cursor(EDGAR_KEY, NVIDIA) is None
    assert store.cursor(EDGAR_KEY, MSFT) == NOW.isoformat()

    time[0] += timedelta(days=1)
    second = submit(client, request, "edgar-recover")
    transport = Transport()
    assert jobs.process_one(edgar=transport.client()) == second
    repaired = EvidenceBundleV1.model_validate(jobs.get(second)["evidence"])
    assert [doc.partition for doc in repaired.documents] == [NVIDIA]
    intervals = {row.partition: row.interval for row in repaired.coverage}
    assert intervals[MSFT].start == NOW and intervals[NVIDIA].start == time[0] - timedelta(days=7)
    assert jobs.get(first) == result
