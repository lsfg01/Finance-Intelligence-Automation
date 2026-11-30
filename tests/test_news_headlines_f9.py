from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app import db
from app.intelligence.evidence_test_consumer import read_evidence
from app.main import create_app
from app.news.edgar import BASE, EdgarClient
from app.news.edgar_text import FilingHTML, archive_folder, extract_filing, personnel_events
from app.news.jobs import NewsJobs
from app.news.sources import EDGAR_KEY
from app.news.store import NewsStore

from test_investing_acceptance import confirm, demo, payload
from test_news_edgar import MemoryResponse, NVIDIA, NVIDIA_FILE
from test_news_worker import body, fixed_news_clock, submit


FIXTURES = Path(__file__).parent / "fixtures"
FILING = "0001045810-26-000090"
PRIMARY = "nvda-20261122.htm"
EXHIBIT = "nov23pressrelease.htm"
FOLDER = archive_folder(NVIDIA, FILING)
TITLE = "NVIDIA Board Reinstates Jensen Huang as President, CEO and Board Director"
OTHER_FILING = "0001045810-26-000091"
OTHER_PRIMARY = "nvda-other.htm"


def submissions(*rows):
    keys = "accessionNumber", "primaryDocument", "filingDate", "acceptanceDateTime", "form"
    return {"cik": int(NVIDIA), "filings": {"files": [], "recent": dict(zip(keys, map(list, zip(*rows))))}}


def filed(accession=FILING, name=PRIMARY, day=23):
    return accession, name, f"2026-11-{day}", f"2026-11-{day}T13:57:54Z", "8-K"


class FileResponse(BytesIO):
    def __init__(self, url, payload):
        super().__init__(payload)
        self.url = url

    def geturl(self):
        return self.url


class Transport:
    def __init__(self, records, pages):
        self.records, self.pages = records, pages
        self.calls = []

    def __call__(self, request, timeout):
        url = request.full_url
        self.calls.append(url)
        if url == BASE + NVIDIA_FILE:
            assert timeout == 3.0
            return MemoryResponse(url, self.records)
        assert timeout == 1.5
        data = self.pages[url]
        if data is None:
            raise HTTPError(url, 404, "fixture", {}, BytesIO())
        return FileResponse(url, data)

    def client(self):
        return EdgarClient("test@example.test", self, pause=lambda seconds: None, timer=lambda: 100_000)


@pytest.fixture
def run_news(fixed_news_clock, demo):
    client, path = demo
    saved = confirm(client, payload("Symbol,Name,Exchange,Quantity\nNVDA,NVIDIA,Nasdaq,3\n"))
    version = client.put("/api/sources/config", json={"version": 1, "channels": [
        {"source_id": EDGAR_KEY[0], "section": EDGAR_KEY[1], "enabled": True, "content_types": ["8-K"]},
    ]}).raise_for_status().json()["version"]
    selected = {key: saved[key] for key in ("portfolio_id", "portfolio_version", "valuation_id")}
    request = body(selected, version=version, k=10)
    return client, path, fixed_news_clock, request


def fields(doc):
    return {field["name"]: field for field in doc["fields"]}


def test_issuer_headline_and_narrative_pass_literal_facts_to_consumer(run_news):
    client, path, _, request = run_news
    press = (FIXTURES / "f9_nvda_press.htm").read_bytes()
    narrative = b"""<div>Item 5.02. Election of Directors.</div>
        <div>On November 24, 2026, the Board appointed Maya Solis as Chief Financial Officer, effective immediately.</div>"""
    alternate_url = archive_folder(NVIDIA, OTHER_FILING) + OTHER_PRIMARY
    transport = Transport(submissions(filed(), filed(OTHER_FILING, OTHER_PRIMARY, 24)), {
        FOLDER + PRIMARY: (FIXTURES / "f9_nvda_primary.htm").read_bytes(),
        FOLDER + EXHIBIT: press, alternate_url: narrative,
    })
    news = NewsJobs(NewsStore(str(path)))
    selection = submit(client, request, "f9-two-filings")
    assert news.process_one(edgar=transport.client()) == selection
    result = news.get(selection)
    assert result["outcome"] == "ready"
    assert result["evidence"]["policy_version"] == "2"
    exchange = read_evidence(json.dumps(result["evidence"]))
    cards = {fields(card["documents"][0])["accessionNumber"]["value"]: card for card in exchange["cards"]}
    original, constructed = cards[FILING], cards[OTHER_FILING]

    doc = original["documents"][0]
    metadata = fields(doc)
    assert doc["event_on"] == "2026-11-22" and metadata["filingDate"]["value"] == "2026-11-23"
    assert metadata["title"]["value"] == TITLE and metadata["title"]["kind"] == "original_text"
    assert metadata["evidence_url"]["value"] == FOLDER + EXHIBIT
    assert metadata["evidence_section"]["value"] == "Exhibit 99.1"
    assert metadata["evidence_sha256"]["value"] == sha256(press).hexdigest()
    assert metadata["event_date_url"]["value"] == FOLDER + PRIMARY
    assert metadata["event_date_sha256"]["value"] == sha256(transport.pages[FOLDER + PRIMARY]).hexdigest()
    assert original["relations"][0]["evidence"] == {
        "kind": "original_text", "field": "title", "excerpt": TITLE, "start": 0, "end": len(TITLE),
    }

    doc = constructed["documents"][0]
    metadata = fields(doc)
    assert metadata["headline_kind"]["value"] == "constructed"
    assert metadata["title"]["value"] == "NVIDIA · Maya Solis was appointed as Chief Financial Officer"
    assert not metadata["title"]["citable"]
    assert metadata["evidence_section"]["value"] == "Item 5.02"
    assert metadata["evidence_url"]["value"] == alternate_url
    assert doc["event_on"] == "2026-11-24"
    assert constructed["relations"][0]["evidence"]["excerpt"] == "appointed Maya Solis as Chief Financial Officer"
    assert set(transport.calls) == {BASE + NVIDIA_FILE, FOLDER + PRIMARY, FOLDER + EXHIBIT, alternate_url}


def test_inaccessible_press_falls_back_and_sealed_history_stays_identical(run_news):
    client, path, clock, request = run_news
    primary = b"""<div>Item 5.02. Departure of Directors.</div>
        <div>The Board may appoint a new Director at a future meeting.</div>
        <table><tr><td>99.1</td><td><a href="nov23pressrelease.htm">Press Release</a></td></tr></table>"""
    transport = Transport(submissions(filed()), {FOLDER + PRIMARY: primary, FOLDER + EXHIBIT: None})
    news = NewsJobs(NewsStore(str(path)))
    first = submit(client, request, "f9-fallback")
    news.process_one(edgar=transport.client())
    before = news.get(first)
    assert before["outcome"] == "ready" and before["coverage"][0]["status"] == "ok"
    assert fields(before["evidence"]["documents"][0])["title"]["value"] == "NVIDIA · Presentación 8-K"
    assert before["evidence"]["cards"][0]["relations"][0]["evidence"]["field"] == "cik"
    assert transport.calls[-1] == FOLDER + EXHIBIT

    clock[0] += timedelta(minutes=1)
    transport.pages[FOLDER + PRIMARY] = (FIXTURES / "f9_nvda_primary.htm").read_bytes()
    transport.pages[FOLDER + EXHIBIT] = (FIXTURES / "f9_nvda_press.htm").read_bytes()
    second = submit(client, request, "f9-rich")
    news.process_one(edgar=transport.client())
    enriched = news.get(second)
    assert fields(enriched["evidence"]["documents"][0])["title"]["value"] == TITLE
    assert enriched["evidence"]["documents"][0]["version_id"] != before["evidence"]["documents"][0]["version_id"]
    with TestClient(create_app(str(path))) as restarted:
        assert restarted.get(f"/api/news/selections/{first}").raise_for_status().json() == before
    clock[0] += timedelta(minutes=1)
    transport.pages.update({FOLDER + PRIMARY: primary, FOLDER + EXHIBIT: None})
    third = submit(client, request, "f9-fallback-again")
    news.process_one(edgar=transport.client())
    assert fields(news.get(third)["evidence"]["documents"][0])["title"]["value"] == "NVIDIA · Presentación 8-K"
    assert news.get(second) == enriched


@pytest.mark.parametrize("href", (
    "https://elsewhere.test/ex99.htm", "../other.htm", "other.htm?next=external",
    "/Archives/edgar/data/1045810/000104581026000091/other.htm",
))
def test_press_links_cannot_leave_the_same_filing(run_news, href):
    client, path, _, request = run_news
    primary = f'''<div>Item 5.02. Election of Directors.</div>
        <div>On November 22, 2026, Maya Solis resigned as Chief Financial Officer.</div>
        <table><tr><td>99.1</td><td><a href="{href}">Press Release</a></td></tr></table>'''.encode()
    transport = Transport(submissions(filed()), {FOLDER + PRIMARY: primary})
    news = NewsJobs(NewsStore(str(path)))
    selection = submit(client, request, "f9-local-links")
    news.process_one(edgar=transport.client())
    result = news.get(selection)
    assert fields(result["evidence"]["documents"][0])["title"]["value"] == (
        "NVIDIA · Maya Solis resigned as Chief Financial Officer"
    )
    assert transport.calls == [BASE + NVIDIA_FILE, FOLDER + PRIMARY]


def test_legacy_queued_selection_uses_metadata_policy(run_news):
    client, path, clock, request = run_news
    transport = Transport(submissions(filed()), {
        FOLDER + PRIMARY: (FIXTURES / "f9_nvda_primary.htm").read_bytes(),
        FOLDER + EXHIBIT: (FIXTURES / "f9_nvda_press.htm").read_bytes(),
    })
    news = NewsJobs(NewsStore(str(path)))
    first = submit(client, request, "f9-current-policy")
    news.process_one(edgar=transport.client())
    assert fields(news.get(first)["evidence"]["documents"][0])["title"]["kind"] == "original_text"
    clock[0] += timedelta(minutes=1)
    selection = submit(client, request, "f9-legacy-policy")
    with closing(db.connect(str(path))) as conn, conn:
        conn.execute("""
            UPDATE news_selection_jobs SET frozen_json = json_set(frozen_json, '$.policy_version', '1') WHERE id = ?
        """, (selection,))
    transport.calls.clear()
    news.process_one(edgar=transport.client())
    result = news.get(selection)
    assert result["evidence"]["policy_version"] == "1"
    assert result["evidence"]["cards"][0]["relations"][0]["evidence"]["field"] == "cik"
    assert transport.calls == [BASE + NVIDIA_FILE]


def test_primary_headline_and_ambiguous_narrative():
    url = FOLDER + PRIMARY
    title = "NVIDIA Enters a New Credit Agreement"
    primary = FilingHTML(f"<h1>{title}</h1><p>Item 1.01. Entry into a Material Definitive Agreement.</p>".encode())
    original = extract_filing(primary, url, "NVIDIA", None)
    assert original.kind == "original" and original.excerpt == title
    narrative = FilingHTML(b"""<div>Item 5.02. Departure of Directors.</div>
       <p>On May 4, 2026, the Board appointed Saul Boyle as Chief Financial Officer.</p>
       <p>On May 4, 2026, the Board elected Anna Rowe as Chair.</p>""")
    assert len(personnel_events(narrative)) == 2
    assert extract_filing(narrative, url, "NVIDIA", None) is None
