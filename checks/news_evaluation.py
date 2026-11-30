"""Evaluación offline del selector sobre el corpus etiquetado de F7."""

import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import platform
import re
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from app.news.contracts import CompositionMembership, DocumentField, Window
from app.news.ingestion import ingest
from app.news.relevance import ALIASES_VERSION, portfolio_scope
from app.news.selection import RULES_VERSION, select
from app.news.sources import DEFAULT_CONFIG, LEGACY_POLICY_VERSION, Page, Publication
from app.news.store import NewsStore
from app.portfolio.analysis_view import PortfolioAnalysisView


ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests/fixtures/news_evaluation_corpus.json"
TOP = 5
TICKERS = {"A02": "MSFT", "A03": "NVDA", "E04": "SPY"}
VARIANTS = ("ticker", "reglas_nlp")


@dataclass(frozen=True)
class Ranking:
    candidates: set[str]
    slots: tuple[tuple[str, ...], ...]
    links: dict[str, set[tuple[str, str, str]]] | None = None
    broken_citations: int = 0
    unknown_components: int = 0
    amounts_without_weight: int = 0


class CorpusAdapter:
    def __init__(self, publications, calls):
        self.publications = publications
        self.calls = calls

    def fetch(self, section, window, cursor, page):
        self.calls[f"{section.source_id}/{section.section}"] += 1
        return Page(entries=self.publications)


def _window(item):
    start = datetime.fromisoformat(item["start"]).replace(tzinfo=timezone.utc)
    return Window(start=start, end=start + timedelta(days=7))


def _scope(scenario):
    raw = json.loads((ROOT / "docs/ejemplos/analisis_cartera_importada_demo.json").read_bytes())
    view = PortfolioAnalysisView.model_validate(raw["input"]["view"])
    if scenario.get("portfolio") != "sin-nvda-directa":
        return portfolio_scope(view)
    membership = CompositionMembership.model_validate_json(
        (ROOT / "docs/ejemplos/composicion_spy_simulada.json").read_bytes()
    ).model_copy(update={"weight": None})
    scope = portfolio_scope(view, (membership,))
    return scope.model_copy(update={
        "positions": tuple(item for item in scope.positions if item.issuer_id != "NVIDIA"),
        "portfolio_id": "demo-spy-sin-nvda-directa",
        "valuation_id": "demo-spy-sin-nvda-directa-v1",
    })


def _ticker(ingress, config, scope) -> Ranking:
    tickers = sorted({TICKERS[pos.instrument_id] for pos in scope.positions if pos.instrument_id in TICKERS})
    pattern = re.compile(rf"(?<!\w)(?:{'|'.join(tickers)})(?!\w)", re.IGNORECASE) if tickers else None
    priorities = {channel.key: channel.priority for channel in config.channels}
    documents = sorted(ingress.documents, key=lambda doc: (
        priorities[doc.source_id, doc.section], -doc.published_at.timestamp(), doc.version_id,
    ))
    matches = tuple(doc.local_ref for doc in documents if pattern and any(
        field.citable and pattern.search(field.value) for field in doc.fields
    ))
    return Ranking(set(matches), tuple((key,) for key in matches[:TOP]))


def _rules(ingress, config, scope, window, selection_id) -> Ranking:
    result = select(
        selection_id=selection_id, portfolio=scope, config=config, ingress=ingress,
        window=window, requested_at=window.end, sealed_at=window.end + timedelta(minutes=2),
        policy_version=LEGACY_POLICY_VERSION,
    )
    ids = {doc.version_id: doc.local_ref for doc in ingress.documents}
    bundle = result.bundle
    documents = {doc.version_id: doc for doc in bundle.documents}
    serialized = bundle.model_dump(mode="json")
    unknown = {(member.instrument_id, member.issuer_id, member.composition_id)
               for member in scope.components if member.weight is None}
    known_weights = {(member["instrument_id"], member["issuer_id"], member["composition_id"]): member["weight"]
                     for member in serialized["portfolio"]["components"]}
    links = {}
    broken = unknown_links = amounts = 0
    for card in bundle.cards:
        for link in card.relations:
            key = ids[link.document_version_id]
            relation = link.relation, link.theme or link.issuer_id or link.instrument_id, link.role
            links.setdefault(key, set()).add(relation)
            try:
                link.evidence.validate_against(documents[link.document_version_id])
            except (ValueError, KeyError):
                broken += 1
            component = (link.instrument_id, link.issuer_id, link.composition_id)
            if link.relation == "composition" and component in unknown:
                unknown_links += 1
                weighted_fields = {"amount", "exposure", "weight", "known_value"} & link.model_dump().keys()
                amounts += bool(weighted_fields or known_weights[component] is not None)
    return Ranking(
        {ids[item.document_version_id] for item in result.audit if item.rank is not None},
        tuple(tuple(ids[version] for version in card.document_versions) for card in bundle.cards),
        links, broken, unknown_links, amounts,
    )


def _ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def _score(ranking, eligible, scenario_id):
    pertinent = {row["fact"] for row in eligible.values() if row["links"]}
    direct = {row["fact"] for row in eligible.values() if any(link[0] == "direct" for link in row["links"])}
    essential = {row["fact"] for row in eligible.values() if row.get("essential")}
    found = {eligible[key]["fact"] for key in ranking.candidates}
    top = set()
    duplicate = false_top = 0
    errors = []

    def error(kind, key, **details):
        row = eligible[key]
        errors.append({"kind": kind, "window": scenario_id, "publication": key, "fact": row["fact"],
                       "source": row["source"], "relations": sorted({link[0] for link in row["links"]}) or ["irrelevante"],
                       **details})

    for group in ranking.slots:
        key = group[0]
        fact = eligible[key]["fact"]
        if fact not in pertinent:
            false_top += 1
            error("falso_positivo_top", key)
        if fact in top:
            duplicate += 1
            error("hecho_repetido_top", key)
        top.add(fact)
        for member in group[1:]:
            if eligible[member]["fact"] != fact:
                error("agrupación_incorrecta", member, representative=key)
    selected = {key for group in ranking.slots for key in group}
    for key, row in eligible.items():
        if row["links"] and key not in ranking.candidates:
            error("publicación_relevante_no_candidata", key,
                  fact_recovered=row["fact"] in found)
        elif not row["links"] and key in ranking.candidates and key not in selected:
            error("falso_positivo_candidato", key)
        if ranking.links is not None and key in selected:
            expected = {tuple(link) for link in row["links"]}
            observed = ranking.links.get(key, set())
            if expected != observed:
                error("relación_o_papel_incorrecto", key, expected=sorted(expected), observed=sorted(observed))
    for fact in sorted(essential - top):
        key = next(key for key, row in eligible.items() if row["fact"] == fact)
        error("imprescindible_ausente_del_top", key)
    return {
        "relevant": len(pertinent), "eligible": len(eligible), "returned": len(ranking.slots),
        "precision_top_5": _ratio(len(top & pertinent) if len(pertinent) >= TOP else 0,
                                  TOP if len(pertinent) >= TOP else 0),
        "direct_coverage_before_k": _ratio(len(found & direct), len(direct)),
        "essential_in_top": _ratio(len(top & essential), len(essential)),
        "sparse_hits": _ratio(len(top & pertinent) if 0 < len(pertinent) < TOP else 0,
                              len(pertinent) if 0 < len(pertinent) < TOP else 0),
        "false_alarms_empty": _ratio(int(bool(false_top)) if not pertinent else 0, int(not pertinent)),
        "false_top_items_empty": false_top if not pertinent else 0,
        "duplicate_top": duplicate,
        "broken_citations": ranking.broken_citations,
        "unknown_component_links": ranking.unknown_components,
        "amounts_without_weight": ranking.amounts_without_weight,
        "errors": errors,
    }


RATE_NAMES = ("precision_top_5", "direct_coverage_before_k", "essential_in_top", "sparse_hits", "false_alarms_empty")


def _aggregate(rows, elapsed):
    errors = [error for row in rows for error in row["errors"]]
    grouped = Counter((error["kind"], error["source"], relation) for error in errors for relation in error["relations"])
    stats = {name: _ratio(sum(row[name]["numerator"] for row in rows), sum(row[name]["denominator"] for row in rows))
             for name in RATE_NAMES}
    stats.update({name: sum(row[name] for row in rows) for name in (
        "false_top_items_empty", "duplicate_top", "broken_citations", "unknown_component_links", "amounts_without_weight",
    )})
    elapsed.sort()
    return {
        **stats,
        "latency_ms": {"samples": len(elapsed), "p50": round(median(elapsed), 3),
                       "p95": round(elapsed[ceil(.95 * len(elapsed)) - 1], 3)},
        "errors_by_source_and_relation": [
            {"kind": key[0], "source": key[1], "relation": key[2], "count": count}
            for key, count in sorted(grouped.items())
        ],
        "errors": errors,
    }


def _ingress(scenario, rows, workspace, window, calls):
    disabled = set(scenario.get("disabled", []))
    config = DEFAULT_CONFIG.model_copy(update={
        "themes": ("centros-de-datos",) if scenario["themes"] else (),
        "channels": tuple(channel.model_copy(update={"enabled": channel.source_id not in disabled})
                          for channel in DEFAULT_CONFIG.channels),
    })
    adapters = {}
    for channel in config.channels:
        publications = tuple(Publication(
            row["id"], window.start + timedelta(days=row["day"], hours=9), channel.content_types[0],
            row["language"], (DocumentField(name="title", value=row["title"], kind="fixture_text", citable=True),),
            originator="Equipo de demo F7", fact_ref=row.get("common"),
        ) for row in rows if row["source"] == channel.source_id)
        adapters[channel.key] = CorpusAdapter(publications, calls)
    store = NewsStore(str(workspace / f"{scenario['id']}.sqlite3"))
    store.initialize()
    result = ingest(store, config, window, lambda: window.end + timedelta(minutes=2), adapters,
                    policy_version=LEGACY_POLICY_VERSION)
    eligible = {doc.local_ref for doc in result.documents}
    assert eligible == {row["id"] for row in rows if row["source"] not in disabled}
    return result, config, {row["id"]: row for row in rows if row["id"] in eligible}


def evaluate(workspace: Path, *, split: str, repeats: int = 30) -> dict:
    if repeats < 1 or split not in {"ajuste", "reserva"}:
        raise ValueError("Se requiere un bloque válido y al menos una repetición")
    corpus = json.loads(CORPUS.read_bytes())
    canonical = json.dumps(corpus, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    scenarios = [item for item in corpus["windows"] if item["split"] == split]
    totals = {name: [] for name in VARIANTS}
    elapsed = {name: [] for name in VARIANTS}
    calls = Counter()
    disabled_calls = 0
    forbidden = dict.fromkeys(("network", "market", "models"), 0)
    windows = []

    def forbid(name):
        def forbidden_call(*args, **kwargs):
            forbidden[name] += 1
            raise AssertionError(f"Llamada fuera de la evaluación offline: {name}")
        return forbidden_call

    with ExitStack() as guard:
        for target, name in (
            ("socket.socket.connect", "network"), ("socket.socket.connect_ex", "network"),
            ("app.portfolio.refresh.refresh_market_prices", "market"),
            ("app.portfolio.refresh.refresh_demo_prices", "market"),
            ("app.db.build_analysis", "models"),
            ("app.intelligence.providers.provider_from_env", "models"),
        ):
            guard.enter_context(patch(target, forbid(name)))
        for scenario in scenarios:
            window = _window(scenario)
            scope = _scope(scenario)
            rows = [item for item in corpus["publications"] if item["window"] == scenario["id"]]
            channel_calls = Counter()
            ingress, config, eligible = _ingress(scenario, rows, workspace, window, channel_calls)
            disabled_calls += sum(channel_calls[f"{channel.source_id}/{channel.section}"]
                                  for channel in config.channels if not channel.enabled)
            calls.update(channel_calls)
            scores = {}
            for name, run in (
                ("ticker", lambda: _ticker(ingress, config, scope)),
                ("reglas_nlp", lambda: _rules(ingress, config, scope, window, scenario["id"])),
            ):
                ranking = run()
                for _ in range(repeats):
                    start = perf_counter_ns()
                    measured = run()
                    elapsed[name].append((perf_counter_ns() - start) / 1_000_000)
                    assert measured == ranking
                score = _score(ranking, eligible, scenario["id"])
                totals[name].append(score)
                scores[name] = {key: value for key, value in score.items() if key != "errors"}
            windows.append({"id": scenario["id"], "sources_disabled": scenario.get("disabled", []),
                            "calls_by_channel": dict(sorted(channel_calls.items())), "scores": scores})
    return {
        "split": split, "label_status": corpus["label_status"], "top_k": TOP,
        "corpus_sha256": sha256(canonical).hexdigest(),
        "selector_versions": {"rules": RULES_VERSION, "aliases": ALIASES_VERSION, "policy": LEGACY_POLICY_VERSION},
        "environment": {"python": platform.python_version(), "system": platform.system(),
                        "architecture": platform.machine(), "repeats_per_window": repeats},
        "calls_by_channel": dict(sorted(calls.items())), "disabled_source_calls": disabled_calls,
        "forbidden_calls": forbidden, "windows": windows,
        "variants": {name: _aggregate(totals[name], elapsed[name]) for name in VARIANTS},
    }


def format_report(report):
    def show(metric):
        value = metric["value"]
        return f"{metric['numerator']}/{metric['denominator']} ({value:.2f})" if value is not None else "No evaluable"

    rows = [
        f"Bloque {report['split']}",
        "| Variante | Precisión top 5 | Cobertura directa antes de K | Imprescindibles | Aciertos en ventanas cortas | Ventanas vacías con falsas alarmas | p50/p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, result in report["variants"].items():
        cells = [show(result[key]) for key in RATE_NAMES]
        latency = result["latency_ms"]
        rows.append(f"| {name} | {' | '.join(cells)} | {latency['p50']:.3f}/{latency['p95']:.3f} |")
    rows.append("Llamadas por canal: " + json.dumps(report["calls_by_channel"], ensure_ascii=False))
    for name, result in report["variants"].items():
        rows.extend(f"{name} · {error['window']} · {error['publication']} · {error['source']} · "
                    f"{'/'.join(error['relations'])} · {error['kind']}" for error in result["errors"])
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("ajuste", "reserva"), required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="news-evaluation-") as workspace:
        report = evaluate(Path(workspace), split=args.split)
    print(format_report(report))
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
