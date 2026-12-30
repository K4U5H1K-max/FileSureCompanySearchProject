"""SQLite schema DDL, FTS5 trigram compatibility probe, and safe read-only URI helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import quote

from backend.app.config import MIN_SQLITE_VERSION


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    company_number TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    old_name TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL,
    state_normalized TEXT NOT NULL,
    incorporated TEXT NOT NULL,
    incorporated_year INTEGER NOT NULL,
    status TEXT NOT NULL,
    status_tone TEXT NOT NULL,
    paid_up_capital_inr INTEGER NOT NULL,
    capital_display TEXT NOT NULL,

    -- Normalized lookup fields
    norm_cin TEXT NOT NULL UNIQUE,
    norm_name TEXT NOT NULL,
    norm_old_name TEXT NOT NULL DEFAULT '',
    norm_core_name TEXT NOT NULL,
    norm_core_old_name TEXT NOT NULL DEFAULT '',
    name_entity_class TEXT NOT NULL,
    old_name_entity_class TEXT NOT NULL DEFAULT 'NONE',
    phonetic_tokens_name TEXT NOT NULL DEFAULT '',
    phonetic_tokens_old TEXT NOT NULL DEFAULT '',

    -- Structured CIN segments (populated only from valid 21-char CINs — DP6)
    cin_listing_flag TEXT NOT NULL,
    cin_nic TEXT NOT NULL,
    cin_roc TEXT NOT NULL,
    cin_year TEXT NOT NULL,
    cin_entity_type TEXT NOT NULL,
    cin_reg_no TEXT NOT NULL,
    cin_state_year TEXT NOT NULL,
    cin_year_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS token_idf (
    token TEXT PRIMARY KEY,
    doc_freq INTEGER NOT NULL,
    idf REAL NOT NULL
);

-- B-tree indexes for unbounded exact lookup channels & filters (DP3, DP6, DP7)
CREATE INDEX IF NOT EXISTS idx_companies_norm_cin ON companies (norm_cin);
CREATE INDEX IF NOT EXISTS idx_companies_norm_name ON companies (norm_name);
CREATE INDEX IF NOT EXISTS idx_companies_norm_old_name ON companies (norm_old_name) WHERE norm_old_name != '';
CREATE INDEX IF NOT EXISTS idx_companies_norm_core_name ON companies (norm_core_name);
CREATE INDEX IF NOT EXISTS idx_companies_norm_core_old_name ON companies (norm_core_old_name) WHERE norm_core_old_name != '';
CREATE INDEX IF NOT EXISTS idx_companies_cin_reg_no ON companies (cin_reg_no);
CREATE INDEX IF NOT EXISTS idx_companies_cin_nic ON companies (cin_nic);
CREATE INDEX IF NOT EXISTS idx_companies_cin_state_year ON companies (cin_state_year);
CREATE INDEX IF NOT EXISTS idx_companies_cin_year_type ON companies (cin_year_type);
CREATE INDEX IF NOT EXISTS idx_companies_status_state ON companies (status, state_normalized);
CREATE INDEX IF NOT EXISTS idx_companies_sort_default ON companies (state_normalized, company_number);

-- Channel 4: FTS5 token-based retrieval (unicode61)
CREATE VIRTUAL TABLE IF NOT EXISTS companies_fts USING fts5(
    norm_name,
    norm_old_name,
    phonetic_tokens_name,
    phonetic_tokens_old,
    content='companies',
    content_rowid='id',
    tokenize='unicode61'
);

-- Channel 5: FTS5 trigram-based substring/fuzzy retrieval
-- (detail='full' is required so SQLite supports >=4-char substring/phrase MATCH queries)
CREATE VIRTUAL TABLE IF NOT EXISTS companies_trigram USING fts5(
    norm_name,
    norm_old_name,
    norm_cin,
    content='companies',
    content_rowid='id',
    tokenize='trigram'
);
"""


def check_fts5_trigram_support(conn: sqlite3.Connection) -> dict[str, object]:
    """Verify SQLite version, ENABLE_FTS5 compile option, and trigram tokenizer probe.

    Raises RuntimeError if the runtime environment cannot support Approach B's FTS5 trigram index.
    """
    version_info = sqlite3.sqlite_version_info
    version_str = sqlite3.sqlite_version
    if version_info < MIN_SQLITE_VERSION:
        raise RuntimeError(
            f"SQLite {version_str} is too old for FTS5 trigram tokenizer; "
            f"requires >= {'.'.join(map(str, MIN_SQLITE_VERSION))}."
        )

    compile_options = [row[0] for row in conn.execute("PRAGMA compile_options").fetchall()]
    has_fts5 = any("ENABLE_FTS5" in opt.upper() for opt in compile_options)
    if not has_fts5:
        # Some builds omit ENABLE_FTS5 in PRAGMA compile_options while still compiling FTS5;
        # the temp-table probe below is the authoritative runtime check.
        pass

    try:
        conn.execute("CREATE VIRTUAL TABLE temp._fts5_trigram_probe USING fts5(x, tokenize='trigram')")
        conn.execute("DROP TABLE temp._fts5_trigram_probe")
    except sqlite3.OperationalError as exc:
        raise RuntimeError(f"SQLite FTS5 trigram tokenizer probe failed on {version_str}: {exc}") from exc

    return {
        "sqlite_version": version_str,
        "has_enable_fts5_option": has_fts5,
        "trigram_tokenizer": True,
    }


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all tables, B-tree indexes, and FTS5 virtual tables."""
    conn.executescript(SCHEMA_SQL)


def populate_fts_indexes(conn: sqlite3.Connection) -> None:
    """Rebuild external-content FTS5 tables after bulk inserting into companies."""
    conn.execute("INSERT INTO companies_fts(companies_fts) VALUES('rebuild')")
    conn.execute("INSERT INTO companies_trigram(companies_trigram) VALUES('rebuild')")


def build_readonly_uri(db_path: Path) -> str:
    """Build a strictly read-only immutable SQLite URI for safe runtime access."""
    resolved = db_path.resolve().as_posix()
    return f"file:{quote(resolved, safe='/:')}?mode=ro&immutable=1"


def escape_fts5_token(token: str) -> str:
    """Escape and double-quote a single token for safe FTS5 MATCH queries."""
    cleaned = token.replace('"', '""').strip()
    if not cleaned:
        return ""
    return f'"{cleaned}"'
