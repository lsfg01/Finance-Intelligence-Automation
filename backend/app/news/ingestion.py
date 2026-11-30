from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
from time import monotonic
from collections.abc import Callable, Mapping

from .contracts import Coverage, DocumentVersion, SourceConfig, Window
from .sources import Adapter, CATALOG, Publication, SampleAdapter, Section, validate_channels
from .store import NewsStore


@dataclass(frozen=True)
class IngestionResult:
    documents: tuple[DocumentVersion, ...]
    coverage: tuple[Coverage, ...]


def _version(section: Section, entry: Publication, captured_at: datetime) -> DocumentVersion:
    fields = tuple(field for field in entry.fields
                   if field.kind == "fixture_text" and field.name in {"title", "summary"})
    data = {
        "document_id": f"{section.source_id}:{section.section}:{entry.provider_id}",
        "source_id": section.source_id,
        "section": section.section,
        "publisher": section.publisher,
        "originator": entry.originator,
        "local_ref": entry.provider_id,
        "content_type": entry.content_type,
        "origin": "sample",
        "language": entry.language,
        "published_at": entry.published_at,
        "fact_ref": entry.fact_ref,
        "field_hash": DocumentVersion.hash_fields(fields),
    }
    version_id = sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    return DocumentVersion(version_id=version_id, fields=fields, captured_at=captured_at, **data)


def ingest(
    store: NewsStore, config: SourceConfig, window: Window, clock: Callable[[], datetime],
    adapters: Mapping[tuple[str, str], Adapter] | None = None, *,
    channel_windows: Mapping[tuple[str, str], Window] | None = None,
    manual: bool = True, max_pages: int = 16, max_bytes: int = 512_000, max_seconds: float = 5,
) -> IngestionResult:
    validate_channels(config)
    coverage = []
    documents = []
    adapters = adapters or {}
    for channel in config.channels:
        key = channel.key
        attrs = {"source_id": key[0], "section": key[1],
                 "mode": "link" if channel.manual_url else "sample"}
        if not channel.enabled or channel.manual_url:
            result = Coverage(**attrs, status="disabled" if not channel.enabled else "link")
            with store.transaction() as conn:
                _record(conn, result, clock())
            coverage.append(result)
            continue

        section = CATALOG[key]
        covered_window = (channel_windows or {}).get(key, window)
        capture_window = covered_window if manual else Window(
            start=covered_window.start - timedelta(days=1), end=covered_window.end,
        )
        adapter = adapters.get(key, SampleAdapter())
        old_cursor = store.cursor(key)
        page, next_cursor = None, old_cursor
        seen_pages = set()
        pending = {}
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
                    if entry.content_type in (channel.content_types or section.content_types):
                        document = _version(section, entry, clock())
                        pending.setdefault(document.version_id, document)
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
            message = str(error) if type(error) is ValueError and str(error) in {
                "Límite de captura alcanzado", "Paginación repetida", "Límite de páginas alcanzado"
            } else "Respuesta inválida o adaptador no disponible"
            result = Coverage(**attrs, status="failed", received=received, error=message)
            with store.transaction() as conn:
                _record(conn, result, clock())
        else:
            with store.transaction() as conn:
                conn.execute("BEGIN IMMEDIATE")
                late = 0
                for document in pending.values():
                    insert = conn.execute("INSERT OR IGNORE INTO news_documents VALUES (?, ?, ?, ?)",
                                          (document.version_id, *key, document.model_dump_json()))
                    if insert.rowcount and document.published_at <= covered_window.start:
                        late += 1
                if not manual and next_cursor is not None:
                    conn.execute("""
                        INSERT INTO news_cursors VALUES (?, ?, '', ?)
                        ON CONFLICT(source_id, section, partition) DO UPDATE SET cursor=excluded.cursor
                        WHERE news_cursors.cursor IS ?
                    """, (*key, next_cursor, old_cursor))
                cached = conn.execute(
                    "SELECT payload_json FROM news_documents WHERE source_id=? AND section=? ORDER BY version_id", key
                ).fetchall()
                candidates = tuple(DocumentVersion.model_validate_json(row[0]) for row in cached)
                observed_at = clock()
                eligible = tuple(item for item in candidates
                                 if covered_window.start < item.published_at <= covered_window.end
                                 and item.captured_at <= observed_at
                                 and item.content_type in (channel.content_types or section.content_types)
                                 and item.language in config.languages)
                result = Coverage(**attrs, status="ok" if eligible else "empty", interval=covered_window,
                                  received=received, admitted=len(eligible), late=late)
                _record(conn, result, clock())
                documents.extend(eligible)
        coverage.append(result)
    return IngestionResult(tuple(documents), tuple(coverage))


def _record(conn, result: Coverage, now: datetime):
    conn.execute("INSERT INTO news_attempts(source_id,section,recorded_at,coverage_json) VALUES (?, ?, ?, ?)",
                 (result.source_id, result.section, now.isoformat(), result.model_dump_json()))
