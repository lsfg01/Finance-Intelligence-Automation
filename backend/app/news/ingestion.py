from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
from time import monotonic
from collections.abc import Callable, Mapping

from .contracts import Channel, Coverage, DocumentVersion, SourceConfig, Window
from .edgar import EdgarAdapter, EdgarClient, EdgarError, configured_edgar
from .sources import (
    Adapter, CATALOG, EDGAR_KEY, EDGAR_METADATA, EDGAR_TEXT_METADATA, POLICY_VERSION,
    Publication, SampleAdapter, Section, edgar_excerpt, validate_channels,
)
from .store import NewsStore


@dataclass(frozen=True)
class IngestionResult:
    documents: tuple[DocumentVersion, ...]
    coverage: tuple[Coverage, ...]


def _version(section: Section, entry: Publication, captured_at: datetime, policy_version: str) -> DocumentVersion:
    kind, allowed = "fixture_text", {"title", "summary"}
    excerpt = None
    if section.key == EDGAR_KEY:
        kind, allowed = "source_metadata", EDGAR_METADATA
        if policy_version == POLICY_VERSION and (excerpt := edgar_excerpt(entry.fields)):
            allowed |= EDGAR_TEXT_METADATA
    fields = tuple(field for field in entry.fields if field.kind == kind and field.name in allowed)
    if excerpt is not None:
        fields += (excerpt,)
    data = {
        "document_id": f"{section.source_id}:{section.section}:{entry.provider_id}",
        "source_id": section.source_id,
        "section": section.section,
        "publisher": section.publisher,
        "originator": entry.originator,
        "local_ref": entry.provider_id if section.mode == "sample" else None,
        "content_type": entry.content_type,
        "origin": "external" if section.mode == "live" else "sample",
        "language": entry.language,
        "published_at": entry.published_at,
        "fact_ref": entry.fact_ref,
        "field_hash": DocumentVersion.hash_fields(fields),
    }
    if section.mode == "live":
        data["canonical_url"] = entry.canonical_url
    if excerpt is not None and entry.event_on:
        data["event_on"] = entry.event_on
    version_id = sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    return DocumentVersion(version_id=version_id, fields=fields, captured_at=captured_at, **data)


def ingest(
    store: NewsStore, config: SourceConfig, window: Window, clock: Callable[[], datetime],
    adapters: Mapping[tuple[str, str], Adapter] | None = None, *,
    channel_windows: Mapping[tuple[str, str, str], Window] | None = None,
    edgar_ciks: tuple[str, ...] = (), edgar: EdgarClient | None = None,
    edgar_names: Mapping[str, str] | None = None,
    edgar_gaps: tuple[str, ...] = (), edgar_directory_error: str | None = None,
    policy_version: str = POLICY_VERSION,
    manual: bool = True, max_pages: int = 16, max_bytes: int = 512_000, max_seconds: float = 5,
) -> IngestionResult:
    validate_channels(config)
    coverage = []
    documents = []
    adapters = adapters or {}
    for channel in config.channels:
        key = channel.key
        section = CATALOG.get(key)
        mode = "link" if channel.manual_url else section.mode
        attrs = {"source_id": key[0], "section": key[1], "mode": mode}
        if not channel.enabled or channel.manual_url:
            result = Coverage(**attrs, status="disabled" if not channel.enabled else "link")
            with store.transaction() as conn:
                _record(conn, result, clock())
            coverage.append(result)
            continue

        partitions = edgar_ciks if key == EDGAR_KEY else ("",)
        if not partitions or (key == EDGAR_KEY and (edgar_gaps or edgar_directory_error)):
            result = Coverage(
                **attrs, status="failed" if edgar_directory_error else "empty", error=edgar_directory_error,
                gaps=edgar_gaps or (() if edgar_directory_error else ("La cartera no tiene emisores EDGAR admitidos",)),
            )
            with store.transaction() as conn:
                _record(conn, result, clock())
            coverage.append(result)
        for partition in partitions:
            try:
                if key == EDGAR_KEY:
                    edgar = edgar or configured_edgar()
                    adapter = EdgarAdapter(edgar, partition, channel.content_types or section.content_types,
                                           (edgar_names or {}).get(partition))
                else:
                    adapter = adapters.get(key, SampleAdapter())
            except EdgarError as error:
                result = Coverage(**attrs, partition=partition, status="failed", error=str(error))
                with store.transaction() as conn:
                    _record(conn, result, clock())
                coverage.append(result)
                continue
            covered_window = (channel_windows or {}).get((*key, partition), window)
            found, result = _ingest_partition(
                store, section, channel, partition, config.languages, covered_window, clock, adapter,
                manual=manual, max_pages=max_pages, max_bytes=max_bytes, max_seconds=max_seconds,
                policy_version=policy_version,
            )
            documents.extend(found)
            coverage.append(result)
    return IngestionResult(tuple(documents), tuple(coverage))


def _ingest_partition(
    store: NewsStore, section: Section, channel: Channel, partition: str, languages: tuple[str, ...],
    window: Window, clock: Callable[[], datetime], adapter: Adapter, *,
    manual: bool, max_pages: int, max_bytes: int, max_seconds: float, policy_version: str,
) -> tuple[tuple[DocumentVersion, ...], Coverage]:
    key = section.key
    attrs = {"source_id": key[0], "section": key[1], "mode": section.mode, "partition": partition or None}
    content_types = channel.content_types or section.content_types
    capture_window = window if manual else Window(start=window.start - timedelta(days=1), end=window.end)
    old_cursor = store.cursor(key, partition)
    page, next_cursor = None, old_cursor
    seen_pages = set()
    pending = {}
    filings = {}
    received = size = 0
    started = monotonic()
    try:
        for _ in range(max_pages):
            batch = adapter.fetch(section, capture_window, None if manual else old_cursor, page)
            received += len(batch.entries)
            size += sum(len(field.value.encode("utf-8")) for entry in batch.entries for field in entry.fields)
            if size > max_bytes or monotonic() - started > max_seconds:
                raise ValueError("Límite de captura alcanzado")
            for entry in batch.entries:
                if entry.content_type in content_types:
                    document = _version(section, entry, clock(), policy_version)
                    if document.partition != (partition or None):
                        raise ValueError("Documento de otra partición")
                    pending.setdefault(document.version_id, document)
                    if (policy_version == POLICY_VERSION and entry.primary_document and entry.language in languages
                            and window.start < entry.published_at <= window.end):
                        filings.setdefault(document.version_id, entry)
            next_cursor = batch.cursor if batch.cursor is not None else next_cursor
            page = batch.next_page
            if page is None:
                break
            if page in seen_pages:
                raise ValueError("Paginación repetida")
            seen_pages.add(page)
        else:
            raise ValueError("Límite de páginas alcanzado")
    except (OSError, ValueError) as error:
        message = str(error) if isinstance(error, EdgarError) or str(error) in {
            "Límite de captura alcanzado", "Paginación repetida", "Límite de páginas alcanzado"
        } else "Respuesta inválida o adaptador no disponible"
        result = Coverage(**attrs, status="failed", received=received, error=message)
        with store.transaction() as conn:
            _record(conn, result, clock())
        return (), result

    if isinstance(adapter, EdgarAdapter):
        deadline = monotonic() + 4
        for version_id, entry in sorted(filings.items(), key=lambda item: item[1].published_at, reverse=True)[:4]:
            if monotonic() >= deadline:
                break
            enriched = adapter.enrich(entry, deadline)
            if enriched is not entry:
                pending.pop(version_id)
                document = _version(section, enriched, clock(), policy_version)
                pending[document.version_id] = document

    # A filing observed again uses the evidence available on this attempt. Sealed bundles retain prior editions.
    current_filings = {item.document_id: item.version_id for item in pending.values()
                       if key == EDGAR_KEY and item.content_type in {"8-K", "8-K/A"}}

    with store.transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        late = 0
        for document in pending.values():
            insert = conn.execute("INSERT OR IGNORE INTO news_documents VALUES (?, ?, ?, ?)",
                                  (document.version_id, *key, document.model_dump_json()))
            if insert.rowcount and document.published_at <= window.start:
                late += 1
        if not manual and next_cursor is not None:
            conn.execute("""
                INSERT INTO news_cursors VALUES (?, ?, ?, ?)
                ON CONFLICT(source_id, section, partition) DO UPDATE SET cursor=excluded.cursor
                WHERE news_cursors.cursor IS ?
            """, (*key, partition, next_cursor, old_cursor))
        cached = conn.execute(
            "SELECT payload_json FROM news_documents WHERE source_id=? AND section=? ORDER BY version_id", key
        ).fetchall()
        candidates = (DocumentVersion.model_validate_json(row[0]) for row in cached)
        observed_at = clock()
        eligible = tuple(item for item in candidates
                         if item.partition == (partition or None)
                         and window.start < item.published_at <= window.end
                         and item.captured_at <= observed_at
                         and current_filings.get(item.document_id, item.version_id) == item.version_id
                         and (policy_version == POLICY_VERSION or edgar_excerpt(item.fields) is None)
                         and item.content_type in content_types and item.language in languages)
        result = Coverage(**attrs, status="ok" if eligible else "empty", interval=window,
                          received=received, admitted=len(eligible), late=late)
        _record(conn, result, clock())
    return eligible, result


def _record(conn, result: Coverage, now: datetime):
    conn.execute("INSERT INTO news_attempts(source_id,section,recorded_at,coverage_json) VALUES (?, ?, ?, ?)",
                 (result.source_id, result.section, now.isoformat(), result.model_dump_json()))
