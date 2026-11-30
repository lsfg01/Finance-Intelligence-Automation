from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AwareDatetime, Field

from app.intelligence.portfolio_test import AnalysisSelection
from app.portfolio.analysis_view import PortfolioAnalysisView
from app.portfolio.fixtures import DEMO_INSTRUMENTS, DEMO_LISTINGS
from app.portfolio.models import DomainModel
from app.portfolio.valuation_store import ValuationSnapshotStore

from .contracts import Coverage, PortfolioScope, Positive, SourceConfig, Window
from .edgar import EdgarClient, EdgarError, configured_edgar, portfolio_ciks
from .identities import HoldingIdentity, SecDirectory, resolve_edgar, sec_references
from .ingestion import ingest
from .relevance import ALIASES_VERSION, CATALOG_ALIASES_VERSION, holding_catalog, portfolio_scope
from .selection import RULES_VERSION, Selection, select
from .sources import EDGAR_KEY, LEGACY_POLICY_VERSION, POLICY_VERSION, Adapter
from .store import NewsStore


SEC_DIRECTORY_TTL = timedelta(days=1)


class ManualWindow(Window):
    mode: Literal["manual"]


class AutomaticWindow(DomainModel):
    mode: Literal["since_last_success"]


class EvidenceRequest(DomainModel):
    source_config_version: Positive
    window: Annotated[ManualWindow | AutomaticWindow, Field(discriminator="mode")]
    top_k: Positive | None = None


class SelectionRequest(DomainModel):
    portfolio_selection: AnalysisSelection
    evidence_request: EvidenceRequest


class ChannelWindow(DomainModel):
    source_id: str
    section: str
    partition: str = ""
    window: Window


class FrozenSelection(DomainModel):
    portfolio: PortfolioScope
    config: SourceConfig
    window: Window
    channel_windows: tuple[ChannelWindow, ...]
    requested_at: AwareDatetime
    manual: bool
    top_k: Positive
    rules_version: str
    aliases_version: str
    policy_version: str
    identities: tuple[HoldingIdentity, ...] | None = None
    edgar_pending: bool = False
    edgar_directory_digest: str | None = None
    edgar_directory_error: str | None = None
    edgar_gaps: tuple[str, ...] = ()

    def ciks(self) -> tuple[str, ...]:
        if self.identities is None:
            return portfolio_ciks(self.portfolio)
        return tuple(sorted({identity.cik for identity in self.identities if identity.cik}))


@dataclass(frozen=True)
class Claim:
    selection_id: str
    token: str
    frozen: FrozenSelection


class SelectionConflict(ValueError):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _delivery_scope(portfolio: PortfolioScope, config: SourceConfig):
    return portfolio.portfolio_id, portfolio.portfolio_version, config.version


class NewsJobs:
    def __init__(self, store: NewsStore, clock: Callable[[], datetime] | None = None):
        self.store = store
        self.clock = _utcnow if clock is None else clock

    def submit(self, request: SelectionRequest, key: str | None) -> dict:
        body = request.model_dump_json()
        valuations = ValuationSnapshotStore(Path(self.store.path))
        with self.store.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if key is not None:
                prior = conn.execute("SELECT * FROM news_selection_jobs WHERE request_key=?", (key,)).fetchone()
                if prior:
                    if prior["request_json"] != body:
                        raise SelectionConflict("La clave ya se usó con otra petición")
                    if prior["status"] == "failed":
                        conn.execute("""
                            UPDATE news_selection_jobs SET status='queued', error=NULL, coverage_json=NULL WHERE id=?
                        """, (prior["id"],))
                        return {"id": prior["id"], "status": "queued"}
                    return {"id": prior["id"], "status": prior["status"]}

            now = self.clock().astimezone(timezone.utc)
            frozen = self._freeze(conn, valuations, request, now)
            selection_id = str(uuid4())
            conn.execute("""
                INSERT INTO news_selection_jobs (id, request_key, request_json, frozen_json, status, requested_at)
                VALUES (?, ?, ?, ?, 'queued', ?)
            """, (selection_id, key, body, frozen.model_dump_json(), _timestamp(now)))
        return {"id": selection_id, "status": "queued"}

    def _freeze(
        self, conn: Connection, valuations: ValuationSnapshotStore, request: SelectionRequest, now: datetime,
    ) -> FrozenSelection:
        evidence = request.evidence_request
        row = conn.execute("SELECT version, payload_json FROM news_configs ORDER BY version DESC LIMIT 1").fetchone()
        if not row or row["version"] != evidence.source_config_version:
            raise SelectionConflict("La configuración solicitada ya no está vigente")
        config = SourceConfig.model_validate_json(row["payload_json"])
        view = self._portfolio(valuations, request.portfolio_selection)
        recovered = valuations.with_holding_references(view.portfolio)
        references = {item.position_id: item.references for item in recovered.positions}
        scope = portfolio_scope(view, references=references)
        identities = holding_catalog(view, references)
        edgar_pending = any(channel.enabled and channel.key == EDGAR_KEY for channel in config.channels)
        if scope.valuation_calculated_at > now:
            raise SelectionConflict("La valoración es posterior a la petición")
        manual = isinstance(evidence.window, ManualWindow)
        if manual and evidence.window.end > now:
            raise SelectionConflict("El corte de publicación es posterior a la petición")
        if manual:
            window = Window(start=evidence.window.start, end=evidence.window.end)
            channel_windows = ()
        else:
            window, channel_windows = self._automatic_windows(conn, scope, config, now, ())
        return FrozenSelection(
            portfolio=scope, config=config, window=window, channel_windows=channel_windows,
            requested_at=now, manual=manual, top_k=evidence.top_k or config.top_k,
            rules_version=RULES_VERSION, aliases_version=CATALOG_ALIASES_VERSION, policy_version=POLICY_VERSION,
            identities=identities, edgar_pending=edgar_pending,
        )

    @staticmethod
    def _portfolio(valuations: ValuationSnapshotStore, selection: AnalysisSelection) -> PortfolioAnalysisView:
        portfolio = valuations.portfolio_version(selection.portfolio_id, selection.portfolio_version)
        valuation = valuations.get(selection.valuation_id)
        if portfolio is None or valuation is None or valuation.portfolio_snapshot_id != portfolio.snapshot_id:
            raise SelectionConflict("La valoración no pertenece a la versión seleccionada")
        instruments = {item.instrument_id for item in portfolio.positions}
        return PortfolioAnalysisView(
            contract_version="1", portfolio=portfolio, valuation=valuation,
            instruments=tuple(item for item in DEMO_INSTRUMENTS if item.instrument_id in instruments),
            listings=tuple(item for item in DEMO_LISTINGS if item.instrument_id in instruments),
        )

    @staticmethod
    def _automatic_windows(
        conn: Connection, portfolio: PortfolioScope, config: SourceConfig, end: datetime, ciks: tuple[str, ...],
    ):
        initial = end - timedelta(days=config.initial_days)
        rows = conn.execute("""
            SELECT source_id, section, partition, cutoff FROM news_delivered_cutoffs
            WHERE portfolio_id=? AND portfolio_version=? AND config_version=? AND cutoff<=?
        """, (*_delivery_scope(portfolio, config), _timestamp(end))).fetchall()
        cutoffs = {(row["source_id"], row["section"], row["partition"]): datetime.fromisoformat(row["cutoff"])
                   for row in rows}
        windows = []
        for channel in config.channels:
            if channel.enabled and channel.manual_url is None:
                partitions = ciks if channel.key == EDGAR_KEY else ("",)
                for partition in partitions:
                    start = min(cutoffs.get((*channel.key, partition), initial), end - timedelta(microseconds=1))
                    windows.append(ChannelWindow(source_id=channel.source_id, section=channel.section,
                                                 partition=partition, window=Window(start=start, end=end)))
        window = Window(start=min((item.window.start for item in windows), default=initial), end=end)
        return window, tuple(windows)

    def _directory(self, edgar: EdgarClient | None, refresh: bool) -> SecDirectory | None:
        with self.store.transaction() as conn:
            row = conn.execute("""
                SELECT fetched_at, payload_json FROM news_sec_directories ORDER BY fetched_at DESC, rowid DESC LIMIT 1
            """).fetchone()
        now = self.clock()
        if row and now - datetime.fromisoformat(row["fetched_at"]) < SEC_DIRECTORY_TTL:
            return SecDirectory.parse(json.loads(row["payload_json"]))
        if not refresh:
            return None
        payload = (edgar or configured_edgar()).fetch_directory()
        try:
            directory = SecDirectory.parse(payload)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise EdgarError("Directorio SEC EDGAR inválido") from None
        with self.store.transaction() as conn:
            conn.execute("""
                INSERT INTO news_sec_directories VALUES (?, ?, ?)
                ON CONFLICT(digest) DO UPDATE SET fetched_at=MAX(fetched_at, excluded.fetched_at)
            """, (directory.digest, _timestamp(self.clock()), json.dumps(payload, ensure_ascii=False)))
        return directory

    def _freeze_edgar(self, claim: Claim, edgar: EdgarClient | None) -> FrozenSelection | None:
        frozen = claim.frozen
        types = {position.position_id: position.asset_type for position in frozen.portfolio.positions}
        refresh = any(not item.cik and sec_references(item, types[item.position_id]) for item in frozen.identities)
        error = None
        try:
            directory = self._directory(edgar, refresh)
        except EdgarError as problem:
            directory, error = None, str(problem)
        portfolio, identities, gaps = resolve_edgar(frozen.portfolio, frozen.identities, directory)
        frozen = frozen.model_copy(update={
            "portfolio": portfolio, "identities": identities, "edgar_pending": False,
            "edgar_directory_digest": directory.digest if directory else None,
            "edgar_directory_error": error, "edgar_gaps": () if error else gaps,
        })
        with self.store.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not frozen.manual:
                _, sec_windows = self._automatic_windows(
                    conn, portfolio, frozen.config, frozen.requested_at, frozen.ciks(),
                )
                windows = frozen.channel_windows + tuple(
                    item for item in sec_windows if (item.source_id, item.section) == EDGAR_KEY
                )
                window = Window(start=min((item.window.start for item in windows), default=frozen.window.start),
                                end=frozen.requested_at)
                frozen = frozen.model_copy(update={"window": window, "channel_windows": windows})
            updated = conn.execute("""
                UPDATE news_selection_jobs SET frozen_json=?
                WHERE id=? AND status='running' AND claim_token=?
            """, (frozen.model_dump_json(), claim.selection_id, claim.token))
            return frozen if updated.rowcount == 1 else None

    def claim(self, lease: timedelta = timedelta(minutes=2)) -> Claim | None:
        with self.store.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            now = self.clock()
            row = conn.execute("""
                SELECT id, frozen_json FROM news_selection_jobs
                WHERE status='queued' OR (status='running' AND lease_until<=?)
                ORDER BY requested_at, id LIMIT 1
            """, (_timestamp(now),)).fetchone()
            if row is None:
                return None
            token = str(uuid4())
            conn.execute("""
                UPDATE news_selection_jobs SET status='running', claim_token=?, lease_until=? WHERE id=?
            """, (token, _timestamp(now + lease), row["id"]))
            return Claim(row["id"], token, FrozenSelection.model_validate_json(row["frozen_json"]))

    def seal(self, claim: Claim, result: Selection, outcome: str, audit: dict) -> bool:
        bundle = result.bundle
        with self.store.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not self._finish(conn, claim, "sealed", None, bundle.coverage):
                return False
            conn.execute("""
                INSERT INTO news_selection_manifests VALUES (?, ?, ?, ?)
            """, (claim.selection_id, outcome, bundle.model_dump_json(), json.dumps(audit, ensure_ascii=False)))
            if not claim.frozen.manual:
                for item in bundle.coverage:
                    if item.status not in {"ok", "empty"} or item.interval is None:
                        continue
                    conn.execute("""
                        INSERT INTO news_delivered_cutoffs VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT DO UPDATE SET cutoff=MAX(cutoff, excluded.cutoff)
                    """, (*_delivery_scope(bundle.portfolio, bundle.configuration),
                          item.source_id, item.section, item.partition or "", _timestamp(item.interval.end)))
        return True

    def fail(self, claim: Claim, error: str, coverage: tuple[Coverage, ...] = ()) -> None:
        with self.store.transaction() as conn:
            self._finish(conn, claim, "failed", error, coverage)

    @staticmethod
    def _finish(
        conn: Connection, claim: Claim, status: str, error: str | None, coverage: tuple[Coverage, ...],
    ) -> bool:
        update = conn.execute("""
            UPDATE news_selection_jobs
            SET status=?, error=?, coverage_json=?, claim_token=NULL, lease_until=NULL
            WHERE id=? AND status='running' AND claim_token=?
        """, (status, error, json.dumps([item.model_dump(mode="json") for item in coverage]),
              claim.selection_id, claim.token))
        return update.rowcount == 1

    def get(self, selection_id: str) -> dict | None:
        with self.store.transaction() as conn:
            row = conn.execute("""
                SELECT j.*, m.outcome, m.bundle_json FROM news_selection_jobs j
                LEFT JOIN news_selection_manifests m ON j.id=m.selection_id WHERE j.id=?
            """, (selection_id,)).fetchone()
        if row is None:
            return None
        frozen = FrozenSelection.model_validate_json(row["frozen_json"])
        coverage = json.loads(row["coverage_json"]) if row["coverage_json"] else []
        empty_reason = None
        if row["outcome"] == "empty":
            statuses = {item["status"] for item in coverage}
            if statuses <= {"disabled", "link"}:
                empty_reason = "manual_links_only" if "link" in statuses else "sources_disabled"
            else:
                if "ok" in statuses:
                    empty_reason = "no_relevant_documents"
                elif frozen.identities is None or any(item["interval"] for item in coverage):
                    empty_reason = "no_new_documents"
                else:
                    empty_reason = "no_resolved_sources"
        result = {
            "id": row["id"], "status": row["status"], "requested_at": frozen.requested_at.isoformat(),
            "window": frozen.window.model_dump(mode="json"), "top_k": frozen.top_k,
            "portfolio_selection": {
                "portfolio_id": frozen.portfolio.portfolio_id,
                "portfolio_version": frozen.portfolio.portfolio_version,
                "valuation_id": frozen.portfolio.valuation_id,
            },
            "source_config_version": frozen.config.version,
            "outcome": row["outcome"], "empty_reason": empty_reason, "error": row["error"],
            "coverage": coverage,
            "evidence": json.loads(row["bundle_json"]) if row["bundle_json"] else None,
        }
        if row["status"] == "failed" and frozen.edgar_directory_error:
            result["new_selection_required"] = True
        return result

    def audit(self, selection_id: str) -> dict | None:
        with self.store.transaction() as conn:
            row = conn.execute("""
                SELECT j.status, m.audit_json FROM news_selection_jobs j
                LEFT JOIN news_selection_manifests m ON j.id=m.selection_id WHERE j.id=?
            """, (selection_id,)).fetchone()
        if row is None:
            return None
        if not row["audit_json"]:
            raise SelectionConflict("La selección todavía no tiene auditoría sellada")
        return json.loads(row["audit_json"])

    def process_one(self, adapters: Mapping[tuple[str, str], Adapter] | None = None,
                    *, edgar: EdgarClient | None = None) -> str | None:
        claim = self.claim()
        if claim is None:
            return None
        frozen = claim.frozen
        coverage = ()
        try:
            if (frozen.rules_version != RULES_VERSION
                    or frozen.policy_version not in {LEGACY_POLICY_VERSION, POLICY_VERSION}
                    or frozen.aliases_version not in {ALIASES_VERSION, CATALOG_ALIASES_VERSION}):
                self.fail(claim, "La versión de selección solicitada no está disponible")
                return claim.selection_id
            if frozen.edgar_pending:
                frozen = self._freeze_edgar(claim, edgar)
                if frozen is None:
                    return claim.selection_id
            ingress = ingest(
                self.store, frozen.config, frozen.window, self.clock, adapters, manual=frozen.manual,
                channel_windows={(item.source_id, item.section, item.partition): item.window
                                 for item in frozen.channel_windows},
                edgar_ciks=frozen.ciks(), edgar=edgar,
                edgar_names={item.cik: item.sec_name for item in frozen.identities or () if item.cik and item.sec_name},
                edgar_gaps=frozen.edgar_gaps, edgar_directory_error=frozen.edgar_directory_error,
                policy_version=frozen.policy_version,
            )
            coverage = ingress.coverage
            queried = [item for item in coverage if item.interval is not None or item.status in {"failed", "partial"}]
            if queried and all(item.status == "failed" for item in queried):
                self.fail(claim, "Fallaron todas las fuentes consultables", coverage)
                return claim.selection_id
            result = select(
                selection_id=claim.selection_id, portfolio=frozen.portfolio, config=frozen.config,
                window=frozen.window, top_k=frozen.top_k, requested_at=frozen.requested_at,
                sealed_at=self.clock(), ingress=ingress,
                identities=frozen.identities,
                policy_version=frozen.policy_version,
            )
            outcome = "partial" if any(item.status in {"failed", "partial"} for item in queried) else (
                "ready" if result.bundle.cards else "empty"
            )
            first = result.first_excluded
            audit = {
                "selection_id": claim.selection_id,
                "entries": [asdict(item) for item in result.audit],
                "counts": asdict(result.counts),
                "funds_without_components": result.funds_without_components,
                "positions_without_identity": result.positions_without_identity,
                "edgar_directory_digest": frozen.edgar_directory_digest,
                "edgar_identity_matches": [
                    {"position_id": item.position_id, "cik": item.cik, "source": item.sec_match}
                    for item in frozen.identities or () if item.cik and any(
                        channel.enabled and channel.key == EDGAR_KEY for channel in frozen.config.channels
                    )
                ],
                "first_excluded": first.model_dump(mode="json") if first else None,
                "first_excluded_documents": [
                    document.model_dump(mode="json") for document in ingress.documents
                    if first and document.version_id in first.document_versions
                ],
            }
            self.seal(claim, result, outcome, audit)
        except Exception:
            self.fail(claim, "No se pudo preparar la selección de noticias", coverage)
        return claim.selection_id
