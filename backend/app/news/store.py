from contextlib import closing, contextmanager

from app import db

from .contracts import DocumentVersion, SourceConfig
from .sources import DEFAULT_CONFIG, validate_channels


class ConfigConflict(ValueError):
    pass


class NewsStore:
    def __init__(self, path: str):
        self.path = path

    @contextmanager
    def transaction(self):
        with closing(db.connect(self.path)) as conn, conn:
            yield conn

    def initialize(self):
        with self.transaction() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS news_configs (
                    version INTEGER PRIMARY KEY,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS news_documents (
                    version_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    section TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS news_cursors (
                    source_id TEXT NOT NULL,
                    section TEXT NOT NULL,
                    partition TEXT NOT NULL,
                    cursor TEXT,
                    PRIMARY KEY(source_id, section, partition)
                );
                CREATE TABLE IF NOT EXISTS news_attempts (
                    attempt_id INTEGER PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    section TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    coverage_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS news_sec_directories (
                    digest TEXT PRIMARY KEY,
                    fetched_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS news_selection_jobs (
                    id TEXT PRIMARY KEY,
                    request_key TEXT UNIQUE,
                    request_json TEXT NOT NULL,
                    frozen_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    lease_until TEXT,
                    claim_token TEXT,
                    error TEXT,
                    coverage_json TEXT
                );
                CREATE INDEX IF NOT EXISTS news_selection_jobs_pending
                    ON news_selection_jobs (status, requested_at);
                CREATE TABLE IF NOT EXISTS news_selection_manifests (
                    selection_id TEXT PRIMARY KEY REFERENCES news_selection_jobs(id),
                    outcome TEXT NOT NULL,
                    bundle_json TEXT NOT NULL,
                    audit_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS news_delivered_cutoffs (
                    portfolio_id TEXT NOT NULL,
                    portfolio_version INTEGER NOT NULL,
                    config_version INTEGER NOT NULL,
                    source_id TEXT NOT NULL,
                    section TEXT NOT NULL,
                    partition TEXT NOT NULL,
                    cutoff TEXT NOT NULL,
                    PRIMARY KEY (portfolio_id, portfolio_version, config_version, source_id, section, partition)
                );
            """)
            conn.execute("INSERT OR IGNORE INTO news_configs VALUES (?, ?)",
                         (DEFAULT_CONFIG.version, DEFAULT_CONFIG.model_dump_json()))

    def config(self, version: int | None = None) -> SourceConfig | None:
        with self.transaction() as conn:
            if version is None:
                row = conn.execute("SELECT payload_json FROM news_configs ORDER BY version DESC LIMIT 1").fetchone()
            else:
                row = conn.execute("SELECT payload_json FROM news_configs WHERE version=?", (version,)).fetchone()
        return SourceConfig.model_validate_json(row[0]) if row else None

    def save_config(self, config: SourceConfig) -> SourceConfig:
        validate_channels(config)
        with self.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute("SELECT MAX(version) FROM news_configs").fetchone()[0]
            if config.version != current:
                raise ConfigConflict("La configuración cambió. Recarga la versión vigente.")
            saved = config.model_copy(update={"version": current + 1})
            conn.execute("INSERT INTO news_configs VALUES (?, ?)", (saved.version, saved.model_dump_json()))
        return saved

    def cursor(self, key: tuple[str, str], partition: str = "") -> str | None:
        with self.transaction() as conn:
            row = conn.execute("SELECT cursor FROM news_cursors WHERE source_id=? AND section=? AND partition=?",
                               (*key, partition)).fetchone()
        return row[0] if row else None

    def documents(self, key: tuple[str, str]) -> tuple[DocumentVersion, ...]:
        with self.transaction() as conn:
            rows = conn.execute("SELECT payload_json FROM news_documents WHERE source_id=? AND section=? ORDER BY version_id",
                                key).fetchall()
        return tuple(DocumentVersion.model_validate_json(row[0]) for row in rows)
