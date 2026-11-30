from dataclasses import replace
from datetime import timedelta

import pytest

from app.news.contracts import Channel, SourceConfig, Window
from app.news.ingestion import ingest
from app.news.sources import DEMO_CAPTURE, DEMO_CUTOFF, Page, SAMPLES
from app.news.store import NewsStore


WINDOW = Window(start=DEMO_CUTOFF - timedelta(days=7), end=DEMO_CUTOFF)
KEY = "investing", "noticias"
CHANNEL = Channel(source_id=KEY[0], section=KEY[1])
NEWS = SAMPLES[KEY][0]


class Pages:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def fetch(self, section, window, cursor, page):
        self.calls.append((section.key, cursor, page))
        result = self.pages[page]
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def store(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("La ingesta offline intentó abrir una conexión externa")

    monkeypatch.setattr("socket.socket.connect", forbidden)
    monkeypatch.setattr("socket.socket.connect_ex", forbidden)
    result = NewsStore(str(tmp_path / "news.sqlite3"))
    result.initialize()
    return result


def collect(store, pages, channels=(CHANNEL,), manual=False, clock=lambda: DEMO_CAPTURE):
    return ingest(store, SourceConfig(version=1, channels=channels), WINDOW, clock, pages, manual=manual)


def test_disabled_link_and_empty_coverage(store):
    link = Channel(source_id="custom", section="reader", manual_url="https://example.org/news")
    disabled = CHANNEL.model_copy(update={"enabled": False})
    empty = Channel(source_id="investing", section="analisis")
    never = Pages({})
    queried = Pages({None: Page(cursor="v1")})
    result = collect(store, {KEY: never, link.key: never, empty.key: queried}, (disabled, link, empty))
    assert [row.status for row in result.coverage] == ["disabled", "link", "empty"]
    assert never.calls == [] and queried.calls == [(empty.key, None, None)]
    assert store.cursor(empty.key) == "v1" and store.cursor(KEY) is None


def test_retry_deduplicates_repeated_entries_and_preserves_corrections(store):
    initial = Pages({None: Page(cursor="previous")})
    collect(store, {KEY: initial})
    first = Page(entries=(NEWS,), next_page="p2", cursor="advance")
    interrupted = Pages({None: first, "p2": OSError("fallo controlado")})
    partial = collect(store, {KEY: interrupted})
    assert partial.coverage[0].status == "failed" and partial.coverage[0].received == 1
    assert store.cursor(KEY) == "previous" and store.documents(KEY) == ()

    repeated_page = Pages({None: first, "p2": first})
    assert collect(store, {KEY: repeated_page}).coverage[0].error == "Paginación repetida"
    assert store.cursor(KEY) == "previous" and store.documents(KEY) == ()

    completed = Pages({None: first, "p2": Page(entries=(NEWS,), cursor="advance")})
    retry = collect(store, {KEY: completed})
    assert completed.calls == [(KEY, "previous", None), (KEY, "previous", "p2")]
    assert retry.coverage[0].received == 2 and retry.coverage[0].admitted == 1
    assert store.cursor(KEY) == "advance"
    original, = store.documents(KEY)
    duplicates = collect(store, {KEY: completed}, clock=lambda: DEMO_CAPTURE + timedelta(minutes=1))
    assert duplicates.documents == (original,)

    correction = replace(NEWS, fields=(NEWS.fields[0].model_copy(update={"value": "Microsoft publica una corrección"}),))
    updated = Pages({None: Page(entries=(correction,), cursor="manual")})
    result = collect(store, {KEY: updated}, manual=True, clock=lambda: DEMO_CAPTURE + timedelta(minutes=3))
    assert store.cursor(KEY) == "advance"
    assert len(result.documents) == 2 and original in result.documents
    assert len({entry.document_id for entry in result.documents}) == 1
    assert len({entry.version_id for entry in result.documents}) == 2


def test_late_arrival_goes_to_cache_outside_delivery_window(store):
    late = replace(NEWS, published_at=WINDOW.start - timedelta(minutes=1))
    adapter = Pages({None: Page(entries=(late,), cursor="through-window")})
    current = collect(store, {KEY: adapter})
    assert current.documents == () and current.coverage[0].late == 1
    expanded = WINDOW.model_copy(update={"start": WINDOW.start - timedelta(days=1)})
    replay = ingest(store, SourceConfig(version=1, channels=(CHANNEL,)), expanded,
                    lambda: DEMO_CAPTURE, {KEY: Pages({None: Page()})})
    assert len(replay.documents) == 1 and replay.documents[0].captured_at == DEMO_CAPTURE
    assert store.cursor(KEY) == "through-window"
