from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from app.news.contracts import EvidenceBundleV1, Window
from app.news.ingestion import ingest
from app.news.selection import select
from app.news.sources import DEFAULT_CONFIG, DEMO_CAPTURE, DEMO_CUTOFF, Page, SAMPLES
from app.news.store import NewsStore


EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "ejemplos" / "evidence_bundle_v1_demo.json"
WINDOW = Window(start=DEMO_CUTOFF - timedelta(days=7), end=DEMO_CUTOFF)


@pytest.fixture
def scenario(tmp_path):
    store = NewsStore(str(tmp_path / "sources.sqlite3"))
    store.initialize()
    scope = EvidenceBundleV1.model_validate_json(EXAMPLE.read_bytes()).portfolio
    config = DEFAULT_CONFIG.model_copy(update={"themes": ("centros-de-datos",)})

    def run(config=config, k=None, adapters=None, reverse=False):
        result = ingest(store, config, WINDOW, lambda: DEMO_CAPTURE, adapters)
        if reverse:
            result = replace(result, documents=tuple(reversed(result.documents)))
        return select(selection_id="acceptance", portfolio=scope, config=config, window=WINDOW,
                      requested_at=DEMO_CUTOFF, sealed_at=DEMO_CAPTURE + timedelta(minutes=3),
                      ingress=result, top_k=k)
    return config, run


def displayed(result):
    by_id = {doc.version_id: doc.local_ref for doc in result.bundle.documents}
    return [tuple(by_id[version] for version in card.document_versions) for card in result.bundle.cards]


def test_a1_and_a2_top_changes_and_explains_cutoff(scenario):
    config, run = scenario
    first = run(k=2)
    assert displayed(first) == [("D01", "D02"), ("D03",)]
    card = first.bundle.cards[0]
    assert "publicación más reciente" in card.reason
    assert "referencia_común" in card.grouping_rule
    assert first.first_excluded.group_id.endswith(":D04")
    assert "clase de relación" in first.first_excluded.reason
    assert first.funds_without_components == ("P-SPY",)
    assert (first.counts.relevant_documents, first.counts.groups, first.counts.top) == (4, 3, 2)
    assert displayed(run(k=3)) == [("D01", "D02"), ("D03",), ("D04",)]
    disabled = config.model_copy(update={"channels": tuple(
        item.model_copy(update={"enabled": False}) if item.source_id == "investing" else item
        for item in config.channels
    )})
    assert displayed(run(config=disabled, k=2)) == [("D03",), ("D04",)]
    assert displayed(first) == [("D01", "D02"), ("D03",)]
    spanish = config.model_copy(update={"languages": ("es",)})
    assert displayed(run(config=spanish)) == [("D01", "D02"), ("D04",)]
    without_theme = config.model_copy(update={"themes": ()})
    assert displayed(run(config=without_theme)) == [("D01", "D02"), ("D03",)]


class Samples:
    def __init__(self, *entries):
        self.entries = entries

    def fetch(self, *args):
        return Page(entries=self.entries)


def test_equal_rank_has_stable_identifier_tiebreaker(scenario):
    _, run = scenario
    key = "investing", "noticias"
    first = replace(SAMPLES[key][0], provider_id="D20", fact_ref=None)
    second = replace(first, provider_id="D21", fields=(
        first.fields[0].model_copy(update={"value": "Microsoft publica otro anuncio"}),
    ))
    adapters = {key: Samples(first, second)}
    result = run(k=5, adapters=adapters)
    assert result == run(k=5, adapters=adapters, reverse=True)
    assert {group[0] for group in displayed(result)[:2]} == {"D20", "D21"}
    assert "identificador estable" in result.bundle.cards[0].reason
    assert result.bundle.cards[0].order_key.stable_id < result.bundle.cards[1].order_key.stable_id


def test_shared_fact_and_independent_opinion_survive_reconfiguration(scenario):
    config, run = scenario
    news = SAMPLES["investing", "noticias"][0]
    mirrored = replace(news, provider_id="D30", content_type="editorial")
    independent = replace(news, provider_id="D31", content_type="perspective")
    adapters = {("a16z", "news-content"): Samples(mirrored), ("sequoia", "perspective"): Samples(independent)}
    result = run(adapters=adapters)
    assert set(displayed(result)[0]) == {"D30", "D01", "D02"}
    assert ("D31",) in displayed(result)
    disabled = config.model_copy(update={"channels": tuple(item for item in config.channels
                                                            if item.source_id != "investing")})
    replay = run(config=disabled, adapters=adapters)
    assert set(displayed(replay)) == {("D30",), ("D31",)}


def test_empty_sources_and_two_assets_one_card(scenario):
    config, run = scenario
    disabled = config.model_copy(update={"channels": tuple(
        item.model_copy(update={"enabled": False}) for item in config.channels
    )})
    empty = run(config=disabled)
    assert empty.bundle.cards == () and {item.status for item in empty.bundle.coverage} == {"disabled"}
    key = "investing", "noticias"
    news = SAMPLES[key][0]
    both = replace(news, fields=(news.fields[0].model_copy(update={"value": "Microsoft y NVIDIA anuncian novedades"}),))
    card = run(adapters={key: Samples(both)}).bundle.cards[0]
    assert {link.issuer_id for link in card.relations} == {"MICROSOFT", "NVIDIA"}
    assert len(card.document_versions) == 1


def test_correction_only_replaces_version_at_eligible_seal(tmp_path):
    store = NewsStore(str(tmp_path / "news.sqlite3"))
    store.initialize()
    scope = EvidenceBundleV1.model_validate_json(EXAMPLE.read_bytes()).portfolio
    key = "investing", "noticias"
    news = SAMPLES[key][0]
    corrected = replace(news, fields=(news.fields[0].model_copy(update={"value": "Microsoft publica una corrección"}),))
    late_capture = DEMO_CAPTURE + timedelta(minutes=5)
    config = DEFAULT_CONFIG
    ingest(store, config, WINDOW, lambda: DEMO_CAPTURE, {key: Samples(news)})
    both = ingest(store, config, WINDOW, lambda: late_capture, {key: Samples(corrected)})

    def seal(at):
        return select(selection_id="time-cutoff", portfolio=scope, config=config, window=WINDOW,
                      requested_at=DEMO_CUTOFF, sealed_at=at, ingress=both)

    before = seal(DEMO_CAPTURE)
    after = seal(late_capture)
    assert before.bundle.documents[0].fields == news.fields
    assert after.bundle.documents[0].fields == corrected.fields
    assert any(entry.reason == "fuera_de_corte" for entry in before.audit)
    assert any(entry.reason == "versión_anterior" for entry in after.audit)
