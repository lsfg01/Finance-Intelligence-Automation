from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from app.news.store import NewsStore


def test_preference_versions_catalog_and_conflict(tmp_path, monkeypatch):
    path = str(tmp_path / "sources.sqlite3")
    monkeypatch.setattr("app.news.sources.SampleAdapter.fetch", lambda *args: 1 / 0)
    with TestClient(create_app(path)) as client:
        catalog = client.get("/api/sources").raise_for_status().json()
        assert {entry["source_id"] for entry in catalog["sections"]} == {"investing", "citadel", "a16z", "sequoia", "sec"}
        assert [entry["mode"] for entry in catalog["sections"] if entry["source_id"] == "sec"] == ["live"]
        original = client.get("/api/sources/config").raise_for_status().json()
        assert len(original["channels"]) == 4
        changed = original | {"channels": [
            {"source_id": "investing", "section": "analisis", "content_types": ["analysis"]},
            {"source_id": "custom", "section": "reader", "manual_url": "https://example.org/news"},
        ]}
        invalid = changed | {"channels": [{"source_id": "unknown", "section": "unknown"}]}
        assert client.put("/api/sources/config", json=invalid).status_code == 422
        with ThreadPoolExecutor(2) as executor:
            responses = list(executor.map(lambda _: client.put("/api/sources/config", json=changed), range(2)))
        assert sorted(response.status_code for response in responses) == [200, 409]
        saved = next(response.json() for response in responses if response.status_code == 200)
        assert saved["version"] == 2
    with TestClient(create_app(path)) as reopened:
        assert reopened.get("/api/sources/config").json() == saved
        assert NewsStore(path).config(1).model_dump(mode="json") == original


def test_additive_migration_reapplies_on_copy_with_history(tmp_path, monkeypatch):
    monkeypatch.setenv("INTELLIGENCE_PROVIDER", "mock")
    old = str(tmp_path / "old.sqlite3")
    db.init_db(old)
    run = db.create_run(old)
    db.process_one(old)
    report = db.get_report(old, db.get_run(old, run["id"])["report_id"])
    # Ejecuta solo el router de cartera sobre la base previa a la migración.
    from pathlib import Path
    from fastapi import FastAPI
    from app.portfolio.routes import valuation_router

    pre_news = FastAPI()
    pre_news.include_router(valuation_router(Path(old)))
    with TestClient(pre_news) as client:
        snapshot = client.post("/api/portfolio/refresh-prices?mode=simulated").raise_for_status().json()
    from contextlib import closing

    copy = str(tmp_path / "copy.sqlite3")
    with closing(db.connect(old)) as source, closing(db.connect(copy)) as target:
        source.backup(target)

    for _ in range(2):
        with TestClient(create_app(copy)) as client:
            assert client.get(f"/api/reports/{report['id']}").json() == report
            assert client.get("/api/portfolio/valuation").json() == snapshot
            assert client.get("/api/sources/config").json()["version"] == 1
