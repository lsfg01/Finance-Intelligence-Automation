from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from app.portfolio.models import AssetType

from .contracts import (
    Coverage, DocumentVersion, EvidenceBundleV1, OrderKey, PortfolioScope, Relation, SelectionCard,
    SourceConfig, Window,
)
from .ingestion import IngestionResult
from .identities import HoldingIdentity
from .relevance import ALIASES_VERSION, CATALOG_ALIASES_VERSION, resolve
from .sources import POLICY_VERSION


RULES_VERSION = "1"
CLASSES = {"direct": 0, "composition": 1, "theme": 2}
CRITERIA = (
    "clase de relación", "fuerza de la evidencia", "prioridad de la fuente",
    "publicación más reciente", "identificador estable",
)
OPINION_TYPES = {"analysis", "opinion", "perspective"}


@dataclass(frozen=True)
class AuditEntry:
    document_version_id: str
    status: str
    reason: str
    group_id: str | None = None
    rank: int | None = None


@dataclass(frozen=True)
class Selection:
    bundle: EvidenceBundleV1
    audit: tuple[AuditEntry, ...]
    first_excluded: SelectionCard | None
    funds_without_components: tuple[str, ...]
    positions_without_identity: tuple[str, ...]
    counts: "SelectionCounts"


@dataclass(frozen=True)
class SelectionCounts:
    received_versions: int
    eligible_documents: int
    relevant_documents: int
    groups: int
    top: int


@dataclass(frozen=True)
class Candidate:
    document: DocumentVersion
    relations: tuple[Relation, ...]
    order: OrderKey


def _key(order: OrderKey):
    return (
        order.relation_class, order.evidence_strength, order.source_priority,
        -order.published_at.timestamp(), order.stable_id,
    )


def _criterion(left: OrderKey, right: OrderKey) -> str:
    return next(name for name, a, b in zip(CRITERIA, _key(left), _key(right)) if a != b)


def _order(document, relations, priority):
    relation = min(
        (CLASSES[link.relation], 1 if link.role == "participant" else 0) for link in relations
    )
    return OrderKey(
        relation_class=relation[0], evidence_strength=relation[1], source_priority=priority,
        published_at=document.published_at, stable_id=document.version_id,
    )


def _fingerprints(document):
    if document.canonical_url:
        yield ("url_canónica", str(document.canonical_url))
    if document.content_type not in OPINION_TYPES:
        if document.fact_ref:
            yield ("referencia_común", document.fact_ref)
        yield ("contenido_idéntico", document.field_hash)


def _groups(candidates):
    parents = list(range(len(candidates)))
    fingerprint_indices = {}
    edges = []

    def root(index):
        while parents[index] != index:
            index = parents[index]
        return index

    for index, candidate in enumerate(candidates):
        for fingerprint in _fingerprints(candidate.document):
            previous = fingerprint_indices.setdefault(fingerprint, index)
            if previous != index:
                parents[root(index)] = root(previous)
                edges.append((index, fingerprint[0]))
    members, rules = defaultdict(list), defaultdict(set)
    for index, candidate in enumerate(candidates):
        members[root(index)].append(candidate)
    for index, label in edges:
        rules[root(index)].add(label)
    return [(group, ", ".join(sorted(rules[index])) or None) for index, group in members.items()]


def select(
    *, selection_id: str, portfolio: PortfolioScope, config: SourceConfig, window: Window,
    requested_at: datetime, sealed_at: datetime, ingress: IngestionResult, top_k: int | None = None,
    identities: tuple[HoldingIdentity, ...] | None = None,
    policy_version: str = POLICY_VERSION,
) -> Selection:
    channels = {item.key: item for item in config.channels if item.enabled and item.manual_url is None}
    allowed = {(row.source_id, row.section, row.mode, row.partition) for row in ingress.coverage
               if row.status in {"ok", "partial"} and row.mode in {"sample", "live"}}
    audit = []
    latest = {}
    candidates = []
    for document in sorted(ingress.documents, key=lambda doc: (doc.captured_at, doc.version_id), reverse=True):
        key = document.source_id, document.section
        mode = "sample" if document.origin == "sample" else "live"
        if (*key, mode, document.partition) not in allowed or key not in channels:
            continue
        if not window.start < document.published_at <= window.end or document.captured_at > sealed_at:
            audit.append(AuditEntry(document.version_id, "excluded", "fuera_de_corte"))
            continue
        if document.language not in config.languages or (
            channels[key].content_types and document.content_type not in channels[key].content_types
        ):
            audit.append(AuditEntry(document.version_id, "excluded", "filtro_de_idioma_o_tipo"))
            continue
        previous = latest.setdefault(document.document_id, document)
        if previous.version_id != document.version_id:
            audit.append(AuditEntry(document.version_id, "excluded", "versión_anterior"))

    for document in latest.values():
        resolved = resolve(document, portfolio, config.themes, identities)
        if not resolved.relations:
            audit.append(AuditEntry(document.version_id, "excluded", resolved.reason))
            continue
        priority = channels[document.source_id, document.section].priority
        candidates.append(Candidate(document, resolved.relations, _order(document, resolved.relations, priority)))

    candidates.sort(key=lambda candidate: _key(candidate.order))
    groups = _groups(candidates)
    groups.sort(key=lambda item: _key(item[0][0].order))
    limit = config.top_k if top_k is None else top_k
    cards = []
    documents = []
    first_excluded = None
    for rank, (group, rule) in enumerate(groups, 1):
        representative = group[0]
        doc = representative.document
        if rank < len(groups):
            criterion = _criterion(representative.order, groups[rank][0][0].order)
            reason = f"Precede al puesto {rank + 1} por {criterion}."
        else:
            reason = f"Coincidencia por {representative.relations[0].reason_code.replace('_', ' ')}."
        card = SelectionCard(
            group_id=min(item.document.document_id for item in group),
            rank=rank, representative=doc.version_id,
            document_versions=tuple(item.document.version_id for item in group),
            relations=tuple(link for item in group for link in item.relations),
            order_key=representative.order, reason=reason, grouping_rule=rule,
        )
        if rank <= limit:
            cards.append(card)
            documents.extend(item.document for item in group)
        elif first_excluded is None:
            first_excluded = card.model_copy(update={
                "reason": f"Fuera del top {limit} por {_criterion(groups[limit - 1][0][0].order, representative.order)}."
                if limit >= 1 else "Fuera del límite de resultados.",
            })
        for item in group:
            if rank > limit:
                status, cause = "excluded", "corte_del_top"
                if limit >= 1:
                    cause = _criterion(groups[limit - 1][0][0].order, representative.order)
            elif item is representative:
                status, cause = "selected", reason
            else:
                status = "grouped"
                cause = f"{rule}. Representante por {_criterion(representative.order, item.order)}."
            audit.append(AuditEntry(item.document.version_id, status, cause, card.group_id, rank))

    bundle = EvidenceBundleV1(
        schema_version="1", selection_id=selection_id, portfolio=portfolio,
        configuration=config, window=window, top_k=limit, requested_at=requested_at, sealed_at=sealed_at,
        rules_version=RULES_VERSION, policy_version=policy_version,
        aliases_version=ALIASES_VERSION if identities is None else CATALOG_ALIASES_VERSION,
        coverage=ingress.coverage, documents=tuple(documents), cards=tuple(cards),
    )
    composed = {item.instrument_id for item in portfolio.components}
    uncovered = tuple(sorted(item.position_id for item in portfolio.positions
                             if item.asset_type in {AssetType.ETF, AssetType.MUTUAL_FUND}
                             and item.instrument_id not in composed))
    unidentified = tuple(sorted(
        (item.position_id for item in portfolio.positions if item.asset_type is None)
        if identities is None else (item.position_id for item in identities if not (item.aliases or item.cik))
    ))
    counts = SelectionCounts(len(ingress.documents), len(latest), len(candidates), len(groups), len(cards))
    return Selection(bundle, tuple(sorted(audit, key=lambda item: item.document_version_id)),
                     first_excluded, uncovered, unidentified, counts)
