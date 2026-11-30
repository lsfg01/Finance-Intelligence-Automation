import json

import pytest

from checks.news_evaluation import CORPUS, ROOT, Ranking, _score, evaluate, format_report


def without_benchmark(report):
    return {
        **{key: value for key, value in report.items() if key != "environment"},
        "variants": {
            name: {key: value for key, value in result.items() if key != "latency_ms"}
            for name, result in report["variants"].items()
        },
    }


def test_corpus_labels_are_complete_and_facts_do_not_cross_temporal_split():
    corpus = json.loads(CORPUS.read_bytes())
    windows = {scenario["id"]: scenario for scenario in corpus["windows"]}
    documents = corpus["publications"]
    assert 40 <= len(documents) <= 60
    assert len({document["id"] for document in documents}) == len(documents)
    assert max(case["start"] for case in windows.values() if case["split"] == "ajuste") < min(
        case["start"] for case in windows.values() if case["split"] == "reserva"
    )
    facts = {}
    for document in documents:
        split = windows[document["window"]]["split"]
        expected = facts.setdefault(document["fact"], split)
        assert expected == split
        assert isinstance(document["links"], list) and (document["links"] or not document.get("essential"))
        assert 0 <= document["day"] < 7
    assert set(facts.values()) == {"ajuste", "reserva"}
    assert len(facts) < len(documents)


def test_metrics_use_five_top_slots_and_count_candidates_before_k():
    rows = {
        str(index): {"fact": f"f{index}", "source": "investing", "links": [["direct", "NVIDIA", "subject"]]}
        for index in range(6)
    }
    ranking = Ranking(set(rows), (("0",), ("1",)))
    score = _score(ranking, rows, "metric-test")
    assert score["precision_top_5"] == {"numerator": 2, "denominator": 5, "value": 0.4}
    assert score["direct_coverage_before_k"] == {"numerator": 6, "denominator": 6, "value": 1.0}
    assert score["false_alarms_empty"]["value"] is None


@pytest.mark.parametrize("split", ["ajuste", "reserva"])
def test_offline_selector_evaluation(tmp_path, split):
    report = evaluate(tmp_path, split=split)
    print(format_report(report))
    recorded = json.loads((ROOT / "docs/arquitectura/RESULTADOS_F7_FUENTES.json").read_bytes())[split]
    assert without_benchmark(report) == without_benchmark(recorded)
    assert report["forbidden_calls"] == {"network": 0, "market": 0, "models": 0}
    assert report["disabled_source_calls"] == 0
    rules = report["variants"]["reglas_nlp"]
    for invariant in ("broken_citations", "amounts_without_weight", "duplicate_top"):
        assert rules[invariant] == 0
    if split == "reserva":
        qualifiers = [window for window in report["windows"]
                      if window["scores"]["reglas_nlp"]["precision_top_5"]["denominator"]]
        assert len(qualifiers) >= 2
        assert rules["precision_top_5"]["value"] >= 0.80
        assert rules["direct_coverage_before_k"]["value"] >= 0.90
        assert rules["unknown_component_links"] > 0
        assert rules["sparse_hits"]["denominator"] > 0
        assert rules["false_alarms_empty"]["denominator"] > 0
        assert rules["false_alarms_empty"]["numerator"] == 0
        assert "investing/noticias" not in report["windows"][1]["calls_by_channel"]
        assert rules["errors_by_source_and_relation"]
