from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
import json

from fastapi.testclient import TestClient

from app import db
from app.intelligence.evidence_test_consumer import read_evidence
from app.main import create_app
from app.news.jobs import NewsJobs
from app.news.sources import Page, SAMPLES
from app.news.store import NewsStore
from app.portfolio import routes as portfolio_routes

from test_investing_acceptance import confirm, counts, demo, payload
from test_news_worker import Export, INVESTING, URL, body, fixed_news_clock, submit, workspace


def test_s1_survives_s2_and_application_restart_without_analysis(tmp_path, fixed_news_clock, monkeypatch, capsys):
    clock = fixed_news_clock
    path = tmp_path / "f4a-selections.sqlite3"

    class PortfolioClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0].astimezone(tz) if tz else clock[0].replace(tzinfo=None)

    monkeypatch.setattr(portfolio_routes, "datetime", PortfolioClock)
    jobs = NewsJobs(NewsStore(str(path)))

    def ordered_versions(bundle):
        documents = {document["version_id"]: document["local_ref"] for document in bundle["documents"]}
        return [
            [(documents[version], version) for version in card["document_versions"]]
            for card in bundle["cards"]
        ]

    with TestClient(create_app(str(path))) as client:
        saved = confirm(client, payload())
        selected = {key: saved[key] for key in ("portfolio_id", "portfolio_version", "valuation_id")}
        s1 = submit(client, body(selected, k=2), "f4a-s1")
        assert jobs.process_one() == s1
        before = client.get(f"{URL}/{s1}").raise_for_status()
        original = before.json()
        original_audit = client.get(f"{URL}/{s1}/audit").raise_for_status().content
        assert original["status"] == "sealed" and original["outcome"] == "ready"
        assert original["portfolio_selection"] == selected
        bundle = original["evidence"]
        assert bundle["selection_id"] == s1 and bundle["coverage"]
        first = ordered_versions(bundle)
        assert [[name for name, _ in group] for group in first] == [["D01", "D02"], ["D03"]]
        assert "publicación más reciente" in bundle["cards"][0]["reason"]
        consumed = read_evidence(json.dumps(bundle))
        assert [[doc["version_id"] for doc in card["documents"]] for card in consumed["cards"]] == [
            [version for _, version in group] for group in first
        ]
        assert counts(path)[:2] == (0, 0)

        clock[0] += timedelta(minutes=15)
        config = client.get("/api/sources/config").raise_for_status().json()
        for channel in config["channels"]:
            if channel["source_id"] == "investing":
                channel["priority"] = 1
        updated_config = client.put("/api/sources/config", json=config).raise_for_status().json()
        note = SAMPLES[INVESTING][0]
        correction = replace(note, fields=(note.fields[0].model_copy(
            update={"value": "Microsoft publica un comunicado corregido"},
        ),))
        s2 = submit(client, body(selected, version=updated_config["version"], k=2), "f4a-s2")
        assert s2 != s1
        assert jobs.process_one({INVESTING: Export(Page(entries=(correction,)))}) == s2
        outcome = client.get(f"{URL}/{s2}").raise_for_status().json()
        second = ordered_versions(outcome["evidence"])
        assert outcome["portfolio_selection"] == selected
        assert [[name for name, _ in group] for group in second] == [["D03"], ["D01", "D02"]]
        assert second[0] == first[1] and second[1][0][1] != first[0][0][1]
        assert counts(path)[:2] == (0, 0)

    def forbidden(*args, **kwargs):
        raise AssertionError("La relectura de una bandeja sellada no puede ejecutar ingesta ni selección")

    monkeypatch.setattr("app.news.jobs.ingest", forbidden)
    monkeypatch.setattr("app.news.jobs.select", forbidden)
    with TestClient(create_app(str(path))) as restarted:
        after = restarted.get(f"{URL}/{s1}").raise_for_status()
        assert after.content == before.content
        assert ordered_versions(after.json()["evidence"]) == first
        assert restarted.get(f"{URL}/{s1}/audit").raise_for_status().content == original_audit
        assert restarted.get(f"{URL}/{s2}").raise_for_status().json() == outcome
        assert restarted.get("/api/reports").raise_for_status().json() == []
        assert counts(path)[:2] == (0, 0)
    with capsys.disabled():
        print(f"\nF4A S1={s1} S2={s2} S1_SHA256={sha256(after.content).hexdigest()}")


def test_corrections_and_restarts_preserve_sealed_selection_and_historical_reports(workspace, monkeypatch):
    client, path, time, selected, store, jobs = workspace
    historical = client.post("/api/analyses").raise_for_status().json()["id"]
    imported = client.post("/api/analyses", json=selected).raise_for_status().json()["id"]
    for run in (historical, imported):
        assert db.process_one(str(path)) == run
    report_paths = [
        "/api/reports/" + client.get(f"/api/analyses/{run}").json()["report_id"]
        for run in (historical, imported)
    ]
    reports = [client.get(url).raise_for_status().json() for url in report_paths]
    old = submit(client, body(selected), "before-correction")
    jobs.process_one()
    original = jobs.get(old)
    original_audit = jobs.audit(old)

    time[0] += timedelta(minutes=15)
    note = SAMPLES[INVESTING][0]
    corrected_note = replace(note, fields=(note.fields[0].model_copy(
        update={"value": "Microsoft publica un comunicado corregido"},
    ),))
    updated = submit(client, body(selected), "after-correction")
    jobs.process_one({INVESTING: Export(Page(entries=(corrected_note,)))})
    corrected = jobs.get(updated)
    assert corrected["evidence"]["documents"][0]["fields"][0]["value"] == corrected_note.fields[0].value
    assert original["evidence"]["documents"][0]["fields"][0]["value"] == note.fields[0].value

    def forbidden(*args, **kwargs):
        raise AssertionError("La relectura no puede consultar fuentes")

    monkeypatch.setattr("app.news.jobs.ingest", forbidden)
    with TestClient(create_app(str(path))) as reopened:
        assert reopened.get(f"{URL}/{old}").json() == original
        assert reopened.get(f"{URL}/{old}/audit").json() == original_audit
        assert reopened.get(f"{URL}/{updated}").json() == corrected
        assert reopened.get(f"{URL}/missing").status_code == 404
        assert reopened.get(f"{URL}/missing/audit").status_code == 404
        assert [reopened.get(url).json() for url in report_paths] == reports


def test_manual_window_does_not_advance_delivered_cutoff(workspace):
    client, path, time, selected, store, jobs = workspace
    first = submit(client, body(selected, mode="since_last_success"), "automatic-first")
    jobs.process_one()
    assert jobs.get(first)["outcome"] == "ready"
    time[0] += timedelta(days=1)
    request = body(selected)
    request["evidence_request"]["window"]["end"] = time[0].isoformat()
    manual = submit(client, request, "manual")
    jobs.process_one()
    assert jobs.get(manual)["outcome"] == "ready"
    time[0] += timedelta(days=1)
    later = submit(client, body(selected, mode="since_last_success"), "automatic-later")
    assert jobs.get(later)["window"]["start"] == jobs.get(first)["window"]["end"]
    jobs.process_one()
    assert jobs.get(later)["outcome"] == "empty"
    assert jobs.get(later)["empty_reason"] == "no_new_documents"
    assert {item["status"] for item in jobs.get(later)["coverage"]} == {"empty"}
