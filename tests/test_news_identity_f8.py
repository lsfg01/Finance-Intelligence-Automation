from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from app.news.contracts import EvidenceBundleV1
from app.news.edgar import BASE
from app.news.identities import SEC_DIRECTORY_URL
from app.news.jobs import NewsJobs
from app.news.sources import EDGAR_KEY, Page, _sample
from app.news.store import NewsStore
from app.portfolio import alpaca

from test_investing_acceptance import confirm, demo, payload, valuation
from test_news_edgar import MemoryResponse, Transport
from test_news_worker import Export, body, fixed_news_clock, submit


FIXTURES = Path(__file__).parent / "fixtures"
APPLE, ORION = "0000320193", "0001234567"
INVESTING = ("investing", "noticias")
CSV = (FIXTURES / "f8_holdings.csv").read_text(encoding="utf-8")
DIRECTORY = (FIXTURES / "f8_sec_directory.json").read_text(encoding="utf-8")


def filing(cik, *, form="8-K"):
    return {"cik": int(cik), "filings": {"files": [], "recent": {
        "form": [form], "accessionNumber": [f"{cik}-26-000024"], "filingDate": ["2026-11-25"],
        "acceptanceDateTime": ["2026-11-25T15:00:00Z"],
    }}}


class DirectoryTransport(Transport):
    def __init__(self):
        super().__init__()
        self.directory = json.loads(DIRECTORY)
        self.files.update({f"CIK{cik}.json": filing(cik) for cik in (APPLE, ORION)})
        self.directory_calls = 0

    def __call__(self, request, timeout):
        if request.full_url == SEC_DIRECTORY_URL:
            self.directory_calls += 1
            if isinstance(self.directory, Exception):
                raise self.directory
            return MemoryResponse(request.full_url, self.directory)
        assert request.full_url.startswith(BASE)
        return super().__call__(request, timeout)


def settings(client, *, edgar=True, editorial=True):
    return client.put("/api/sources/config", json={"version": 1, "channels": [
        {"source_id": EDGAR_KEY[0], "section": EDGAR_KEY[1], "enabled": edgar, "content_types": ["8-K"]},
        {"source_id": INVESTING[0], "section": INVESTING[1], "enabled": editorial},
    ]}).raise_for_status().json()["version"]


def selected(saved):
    return {key: saved[key] for key in ("portfolio_id", "portfolio_version", "valuation_id")}


def editorial():
    return Export(Page(entries=(
        _sample("apple", 26, "news", "Apple presenta nuevos productos"),
        _sample("orion", 26, "news", "Orion Robotics anuncia nuevos productos"),
        _sample("harvest", 26, "news", "Apple harvest expands in Oregon", "en"),
        _sample("incidental", 26, "news", "Otro emisor presenta productos y menciona Apple"),
        _sample("bitcoin", 26, "news", "Bitcoin amplía su presencia"),
    )))


def test_open_portfolio_restarts_and_seals_both_issuers(fixed_news_clock, demo):
    client, path = demo
    saved = confirm(client, payload(CSV))
    with TestClient(create_app(str(path))) as restarted:
        data = valuation(restarted, saved)
    apple, orion, incomplete, bitcoin = data["portfolio"]["positions"]
    assert apple["references"][0] == {
        "provider": "investing.com", "original_symbol": "AAPL.O", "ticker": "AAPL", "exchange": "Nasdaq",
        "mic": "XNAS", "name": "Apple Inc.", "isin": "US0378331005", "provider_id": "apple-fixture",
        "asset_class": "EQUITY", "currency": "USD", "normalization": "investing.com: Nasdaq .O",
    }
    assert orion["references"][0]["ticker"] == "ORBX.B"
    assert incomplete["quantity"] == "1" and incomplete["references"][0]["ticker"] is None
    assert apple["quantity"] == "2" and orion["quantity"] == "3"
    assert data["valuation"]["positions"][0]["quote_value"] == "400"
    assert data["valuation"]["positions"][1]["quote_value"] == "150"

    transport = DirectoryTransport()
    version = settings(client)
    news = NewsJobs(NewsStore(str(path)))
    feeds = editorial()
    second_class = "ORBX.A,Orion Robotics Inc.,NYSE,,orion-class-a,EQUITY,USD,1,70,70,2026-11-20\n"
    duplicate = confirm(client, payload(CSV + second_class, account="Otra cartera F8"))
    request = body(selected(duplicate), mode="since_last_success", version=version, k=10)
    first = submit(client, request, "f8")
    assert transport.directory_calls == 0
    news.process_one({INVESTING: feeds}, edgar=transport.client())
    ready = news.get(first)
    bundle = EvidenceBundleV1.model_validate(ready["evidence"])
    assert transport.directory_calls == 1
    assert [filename for filename, _ in transport.calls] == [f"CIK{cik}.json" for cik in (APPLE, ORION)]
    assert {(row.partition, row.status) for row in bundle.coverage} >= {(APPLE, "ok"), (ORION, "ok")}
    assert {doc.local_ref for doc in bundle.documents if doc.local_ref} == {"apple", "orion", "bitcoin"}
    citations = [(link.instrument_id, link.evidence.excerpt) for card in bundle.cards for link in card.relations]
    assert (apple["instrument_id"], APPLE) in citations
    assert (apple["instrument_id"], "Apple") in citations
    assert sum(excerpt == ORION for _, excerpt in citations) == 2
    assert (bitcoin["instrument_id"], "Bitcoin") in citations
    assert news.audit(first)["positions_without_identity"] == [
        next(item.position_id for item in bundle.portfolio.positions
             if item.instrument_id == incomplete["instrument_id"])
    ]
    before = news.audit(first)["edgar_directory_digest"]
    second = submit(client, body(selected(saved), version=version), "f8-cache-other-portfolio")
    news.process_one({INVESTING: feeds}, edgar=transport.client())
    assert news.get(second)["status"] == "sealed"
    assert transport.directory_calls == 1

    fixed_news_clock[0] += timedelta(days=2)
    transport.directory["data"][0][0] = 998877
    transport.files["CIK0000998877.json"] = filing("0000998877", form="10-Q")
    third = submit(client, body(selected(saved), version=version), "f8-refresh-directory")
    news.process_one({INVESTING: feeds}, edgar=transport.client())
    after = news.get(third)
    assert transport.directory_calls == 2
    assert next(row for row in after["coverage"] if row["partition"] == "0000998877")["status"] == "empty"
    assert news.audit(third)["edgar_directory_digest"] != before
    assert news.get(first) == ready


def test_disabled_edgar_and_legacy_references_remain_editorial(fixed_news_clock, demo):
    client, path = demo
    saved = confirm(client, payload(CSV))
    with closing(db.connect(str(path))) as conn, conn:
        # Recreate the JSON written before the references fields existed.
        for table, field in (("multiactive_portfolios", "positions"), ("valuation_snapshots", "positions"),
                             ("investing_imports", "export")):
            rows = conn.execute(f"SELECT rowid, payload FROM {table}").fetchall()
            for row_id, raw in rows:
                old = json.loads(raw)
                if table == "investing_imports":
                    for row in old[field]["rows"]:
                        row.pop("reference", None)
                else:
                    for row in old[field]:
                        row.get("position", row).pop("references", None)
                conn.execute(f"UPDATE {table} SET payload=? WHERE rowid=?", (json.dumps(old), row_id))
    apple = valuation(client, saved)["portfolio"]["positions"][0]["references"][0]
    assert apple["original_symbol"] == "AAPL.O" and apple["isin"] is None
    version = settings(client, edgar=False)
    news = NewsJobs(NewsStore(str(path)))
    transport = DirectoryTransport()
    selection = submit(client, body(selected(saved), version=version, k=10), "legacy-holdings")
    news.process_one({INVESTING: editorial()}, edgar=transport.client())
    result = news.get(selection)
    assert result["status"] == "sealed"
    assert {doc["local_ref"] for doc in result["evidence"]["documents"]} == {"apple", "orion", "bitcoin"}
    assert transport.directory_calls == 0 and transport.calls == []


def test_ambiguous_ticker_has_editorial_identity_and_no_filing_request(fixed_news_clock, demo):
    client, path = demo
    csv = "Symbol,Name,Quantity\nORBX.B,Orion Robotics Inc.,3\n"
    saved = confirm(client, payload(csv))
    version = settings(client)
    news = NewsJobs(NewsStore(str(path)))
    transport = DirectoryTransport()
    selection = submit(client, body(selected(saved), version=version), "ambiguous")
    news.process_one({INVESTING: editorial()}, edgar=transport.client())
    result = news.get(selection)
    assert result["outcome"] == "ready"
    coverage = next(row for row in result["coverage"] if row["source_id"] == "sec")
    assert coverage["interval"] is None and "ambigua" in coverage["gaps"][0]
    assert result["evidence"]["documents"][0]["local_ref"] == "orion"
    assert transport.directory_calls == 1 and transport.calls == []


def test_filing_retry_keeps_frozen_cik_even_after_cache_changes(fixed_news_clock, demo):
    client, path = demo
    saved = confirm(client, payload("Symbol,Exchange,Quantity\nAAPL,Nasdaq,2\n"))
    version = settings(client, editorial=False)
    news = NewsJobs(NewsStore(str(path)))
    transport = DirectoryTransport()
    transport.files[f"CIK{APPLE}.json"] = OSError("simulated")
    request = body(selected(saved), version=version)
    selection = submit(client, request, "retry-same-cik")
    feed = editorial()
    news.process_one({INVESTING: feed}, edgar=transport.client())
    assert news.get(selection)["status"] == "failed" and feed.calls == []
    fixed_news_clock[0] += timedelta(days=2)
    transport.directory["data"][0][0] = 998877
    transport.files[f"CIK{APPLE}.json"] = filing(APPLE)
    transport.files["CIK0000998877.json"] = filing("0000998877")
    second = submit(client, request, "new-cik")
    news.process_one(edgar=transport.client())
    assert news.get(second)["status"] == "sealed"
    assert news.get(second)["coverage"][0]["partition"] == "0000998877"
    assert submit(client, request, "retry-same-cik") == selection
    news.process_one(edgar=transport.client())
    assert news.get(selection)["status"] == "sealed"
    assert news.get(selection)["coverage"][0]["partition"] == APPLE
    assert transport.directory_calls == 2


def test_unavailable_directory_reports_provider_failure(fixed_news_clock, demo):
    client, path = demo
    saved = confirm(client, payload(CSV))
    version = settings(client, editorial=False)
    news = NewsJobs(NewsStore(str(path)))
    transport = DirectoryTransport()
    transport.directory = OSError("simulated")
    selection = submit(client, body(selected(saved), version=version), "missing-directory")
    news.process_one(edgar=transport.client())
    result = news.get(selection)
    assert result["status"] == "failed" and result["new_selection_required"]
    assert [(row["source_id"], row["status"]) for row in result["coverage"]] == [
        ("sec", "failed"), ("investing", "disabled"),
    ]
    assert transport.directory_calls == 1 and transport.calls == []


def test_reader_returns_the_original_pre_f8_manifest(fixed_news_clock, demo, monkeypatch):
    client, path = demo
    fixture = FIXTURES.parents[1] / "docs" / "ejemplos" / "evidence_bundle_v1_f4a_s1.json"
    bundle = json.loads(fixture.read_bytes())
    selection = bundle["selection_id"]
    frozen = {key: bundle[key] for key in (
        "portfolio", "requested_at", "window", "top_k", "rules_version", "aliases_version", "policy_version",
    )}
    frozen.update(config=bundle["configuration"], channel_windows=[], manual=True)
    with closing(db.connect(str(path))) as conn, conn:
        conn.execute("""
            INSERT INTO news_selection_jobs (id, request_json, frozen_json, status, requested_at, coverage_json)
            VALUES (?, '{}', ?, 'sealed', ?, ?)
        """, (selection, json.dumps(frozen), frozen["requested_at"], json.dumps(bundle["coverage"])))
        conn.execute("INSERT INTO news_selection_manifests VALUES (?, 'ready', ?, '{}')",
                     (selection, json.dumps(bundle)))

    def unexpected(*args):
        raise AssertionError("La lectura del manifiesto no debe resolver identidades")

    monkeypatch.setattr(NewsJobs, "_directory", unexpected)
    result = client.get(f"/api/news/selections/{selection}").raise_for_status().json()
    assert result["status"] == "sealed" and result["evidence"] == bundle
    assert EvidenceBundleV1.model_validate(result["evidence"]).aliases_version == "1"


def test_alpaca_keeps_identity_from_positions(monkeypatch):
    monkeypatch.setattr(alpaca, "request_json", lambda request: [{
        "asset_id": "7248b125-da94-4ce6-9a84-d1883e2013cb",
        "symbol": "ORBX.B", "exchange": "NYSE", "asset_class": "us_equity", "side": "long", "qty": "3",
        "name": "Orion Robotics Inc.", "isin": "US0000000100", "currency": "USD",
    }])
    row, = alpaca.read_positions("token-fixture")
    assert row.reference.provider_id == "7248b125-da94-4ce6-9a84-d1883e2013cb"
    assert row.reference.original_symbol == row.reference.ticker == "ORBX.B"
    assert row.reference.mic == "XNYS"
    assert row.reference.asset_class == "us_equity"


def test_investing_keeps_references_from_lots_and_provider_only_rows(demo):
    client, _ = demo
    csv = (
        "Symbol,Exchange,Asset ID,Quantity\n"
        "AAPL,Nasdaq,,2\n"
        ",,provider-only,1\n"
        "Open Positions\n"
        "Symbol,Exchange,Asset ID,Quantity,ISIN\n"
        "AAPL,Nasdaq,,2,US0378331005\n"
        ",,provider-only,1,\n"
    )
    saved = confirm(client, payload(csv))
    apple, unresolved = valuation(client, saved)["portfolio"]["positions"]
    assert [ref["isin"] for ref in apple["references"]] == [None, "US0378331005"]
    assert unresolved["quantity"] == "1"
    assert unresolved["references"][0]["provider_id"] == "provider-only"
