from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import sys

import pytest

from app import worker
from app.news import jobs as job_module
from app.news.jobs import NewsJobs
from app.news.sources import DEMO_CUTOFF, Page, SAMPLES
from app.news.store import NewsStore

from test_investing_acceptance import ACCEPTANCE_AT, confirm, counts, demo, payload


URL = "/api/news/selections"
INVESTING = ("investing", "noticias")


@pytest.fixture
def fixed_news_clock(monkeypatch):
    time = [ACCEPTANCE_AT]
    monkeypatch.setattr(job_module, "_utcnow", lambda: time[0])
    return time


@pytest.fixture
def workspace(fixed_news_clock, demo):
    client, path = demo
    saved = confirm(client, payload())
    selected = {key: saved[key] for key in ("portfolio_id", "portfolio_version", "valuation_id")}
    store = NewsStore(str(path))
    return client, path, fixed_news_clock, selected, store, NewsJobs(store)


def body(selected, mode="manual", version=1, k=1):
    window = {"mode": mode}
    if mode == "manual":
        window.update(start=(DEMO_CUTOFF - timedelta(days=7)).isoformat(), end=DEMO_CUTOFF.isoformat())
    return {
        "portfolio_selection": selected,
        "evidence_request": {"source_config_version": version, "window": window, "top_k": k},
    }


def submit(client, request, key):
    response = client.post(URL, json=request, headers={"Idempotency-Key": key})
    assert response.status_code == 202, response.text
    assert response.headers["Location"] == f"{URL}/{response.json()['id']}"
    return response.json()["id"]


class Export:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def fetch(self, section, window, cursor, page):
        self.calls.append((window, cursor, page))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_double_post_freezes_csv_selection_and_worker_seals_without_analysis(workspace, monkeypatch, capsys):
    client, path, time, selected, store, jobs = workspace
    request = body(selected)
    with ThreadPoolExecutor(2) as executor:
        ids = list(executor.map(lambda _: submit(client, request, "same-click"), range(2)))
    selection_id = ids[0]
    assert ids == [selection_id, selection_id]
    assert client.get(f"{URL}/{selection_id}").json()["status"] == "queued"
    assert client.get(f"{URL}/{selection_id}/audit").status_code == 409
    assert client.post(URL, json=body(selected, k=2), headers={"Idempotency-Key": "same-click"}).status_code == 409
    invalid = selected | {"valuation_id": "unknown"}
    assert client.post(URL, json=body(invalid)).status_code == 409

    config = client.get("/api/sources/config").json()
    for channel in config["channels"]:
        channel["enabled"] = False
    client.put("/api/sources/config", json=config).raise_for_status()
    assert submit(client, request, "same-click") == selection_id
    assert client.post(URL, json=request).status_code == 409
    newer = confirm(client, payload(payload()["csv"].replace("5.00000000", "2.50000000")))
    assert newer["portfolio_version"] == 2
    assert client.post(URL, json=body(selected | {"valuation_id": newer["valuation_id"]}, version=2)).status_code == 409

    def forbidden(*args, **kwargs):
        pytest.fail("La selección de noticias invocó inteligencia")

    monkeypatch.setattr("app.db.build_analysis", forbidden)
    monkeypatch.setattr("app.db.analyze_portfolio_snapshot", forbidden)
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.setattr(sys, "argv", ["worker", "--once"])
    time[0] += timedelta(minutes=3)
    worker.main()
    assert selection_id in capsys.readouterr().out
    sealed = client.get(f"{URL}/{selection_id}").raise_for_status().json()
    assert sealed["status"] == "sealed" and sealed["outcome"] == "ready"
    assert sealed["portfolio_selection"] == selected and sealed["source_config_version"] == 1
    assert len(sealed["evidence"]["cards"]) == 1
    assert {doc["local_ref"] for doc in sealed["evidence"]["documents"]} == {"D01", "D02"}
    audit = client.get(f"{URL}/{selection_id}/audit").raise_for_status().json()
    assert audit["first_excluded"]["rank"] == 2
    assert [doc["local_ref"] for doc in audit["first_excluded_documents"]] == ["D03"]
    assert counts(path)[:2] == (0, 0)
    assert submit(client, request, "same-click") == selection_id
    assert jobs.process_one() is None

    empty = submit(client, body(selected, version=2), "all-disabled")
    never = Export(AssertionError("No debe llamar al canal desactivado"))
    assert jobs.process_one({INVESTING: never}) == empty
    result = client.get(f"{URL}/{empty}").json()
    assert not never.calls and result["outcome"] == "empty"
    assert result["empty_reason"] == "sources_disabled"
    assert {item["status"] for item in result["coverage"]} == {"disabled"}


def test_expired_claim_cannot_publish_after_reclaim(workspace, monkeypatch):
    client, path, time, selected, store, jobs = workspace
    selection_id = submit(client, body(selected), "lease")
    with ThreadPoolExecutor(2) as executor:
        claims = list(executor.map(lambda _: jobs.claim(), range(2)))
    old, = [claim for claim in claims if claim is not None]
    assert client.get(f"{URL}/{selection_id}").json()["status"] == "running"
    time[0] += timedelta(minutes=3)
    resumed = NewsJobs(NewsStore(str(path)), clock=lambda: time[0])
    seal = resumed.seal

    def attempt_old_seal(current, result, outcome, audit):
        assert current.token != old.token
        assert not seal(old, result, outcome, audit)
        return seal(current, result, outcome, audit)

    monkeypatch.setattr(resumed, "seal", attempt_old_seal)
    assert resumed.process_one() == selection_id
    before = resumed.get(selection_id)
    resumed.fail(old, "Fallo del worker anterior")
    assert resumed.get(selection_id) == before
    with store.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM news_selection_manifests").fetchone()[0] == 1
    assert counts(path)[:2] == (0, 0)


def test_partial_all_failed_retry_and_separate_delivery_cutoffs(workspace):
    client, path, time, selected, store, jobs = workspace
    request = body(selected, mode="since_last_success")
    started = time[0]
    first = submit(client, request, "partial")
    broken = Export(OSError("sin conexión"))
    empty = Export(Page(cursor="empty-ok"))
    investing = Export(Page(entries=SAMPLES[INVESTING], cursor="ok"))
    assert jobs.process_one({INVESTING: investing, ("a16z", "news-content"): broken,
                             ("citadel", "market-insights"): empty}) == first
    result = jobs.get(first)
    assert result["outcome"] == "partial"
    assert {item["status"] for item in result["coverage"]} == {"ok", "empty", "failed"}
    assert jobs.audit(first)["counts"]["top"] == 1

    time[0] += timedelta(days=1)
    identifier = submit(client, request, "failed")
    broken_adapters = {key: broken for key in SAMPLES}
    assert jobs.process_one(broken_adapters) == identifier
    failed = jobs.get(identifier)
    assert failed["status"] == "failed" and failed["evidence"] is None
    assert {row["status"] for row in failed["coverage"]} == {"failed"}
    assert store.cursor(INVESTING) == "ok"
    assert jobs.get(first) == result

    time[0] += timedelta(days=1)
    assert submit(client, request, "failed") == identifier
    assert jobs.process_one({INVESTING: investing}) == identifier
    retry = jobs.get(identifier)
    assert retry["status"] == "sealed"
    assert retry["requested_at"] == failed["requested_at"]
    intervals = {row["source_id"]: row["interval"] for row in retry["coverage"]}
    assert intervals["investing"]["start"] == started.isoformat().replace("+00:00", "Z")
    assert intervals["a16z"]["start"] == (started - timedelta(days=6)).isoformat().replace("+00:00", "Z")
    assert investing.calls[-1][0].start == started - timedelta(days=1)
    assert investing.calls[-1][1] == "ok"
    assert counts(path)[:2] == (0, 0)


def test_retry_after_failure_before_and_after_manifest_commit(workspace, monkeypatch):
    client, path, time, selected, store, jobs = workspace
    request = body(selected, mode="since_last_success")
    selection_id = submit(client, request, "atomic")
    seal = jobs.seal

    with store.transaction() as conn:
        conn.execute("""
            CREATE TRIGGER fail_manifest BEFORE INSERT ON news_selection_manifests
            BEGIN SELECT RAISE(ABORT, 'Interrupción antes del sellado'); END
        """)
    assert jobs.process_one() == selection_id
    assert jobs.get(selection_id)["status"] == "failed"
    with store.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM news_delivered_cutoffs").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM news_selection_manifests").fetchone()[0] == 0
        conn.execute("DROP TRIGGER fail_manifest")
    assert store.cursor(INVESTING) == "demo-1"

    def after(*args):
        seal(*args)
        raise RuntimeError("Interrupción después del sellado")

    assert submit(client, request, "atomic") == selection_id
    # Una respuesta sin novedades reutiliza los documentos de la captura anterior.
    adapter = Export(Page(cursor="demo-1"))
    monkeypatch.setattr(jobs, "seal", after)
    assert jobs.process_one({INVESTING: adapter}) == selection_id
    result = jobs.get(selection_id)
    assert result["status"] == "sealed"
    assert {doc["local_ref"] for doc in result["evidence"]["documents"]} == {"D01", "D02"}
    assert submit(client, request, "atomic") == selection_id and jobs.process_one() is None
    with store.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM news_selection_manifests").fetchone()[0] == 1
