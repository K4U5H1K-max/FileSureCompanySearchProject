"""6-channel read-only SQLite retrieval repository behind a clean abstract port."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Protocol

from backend.app.config import (
    CIN_REGEX,
    DEFAULT_ARTIFACTS_DIR,
    MANIFEST_FILENAME,
    STOP_TOKENS,
)
from backend.app.db_schema import (
    build_readonly_uri,
    check_fts5_trigram_support,
    escape_fts5_token,
)
from backend.app.models import ClassifiedQuery, CompanyRecord, RetrievalResult
from backend.app.normalization import canonical_state_name

# Per-channel safety caps apply ONLY to broad/fuzzy channels (never to exact channels)
DEFAULT_BROAD_CHANNEL_CAP = 500
DEFAULT_QUERY_TIMEOUT_MS = 100

_COLUMN_NAMES = (
    "id",
    "company_number",
    "name",
    "old_name",
    "state",
    "state_normalized",
    "incorporated",
    "incorporated_year",
    "status",
    "status_tone",
    "paid_up_capital_inr",
    "capital_display",
    "norm_cin",
    "norm_name",
    "norm_old_name",
    "norm_core_name",
    "norm_core_old_name",
    "name_entity_class",
    "old_name_entity_class",
    "phonetic_tokens_name",
    "phonetic_tokens_old",
    "cin_listing_flag",
    "cin_nic",
    "cin_roc",
    "cin_year",
    "cin_entity_type",
    "cin_reg_no",
    "cin_state_year",
    "cin_year_type",
)
_SELECT_COLUMNS = ", ".join(_COLUMN_NAMES)
_SELECT_COLUMNS_C = ", ".join(f"c.{col}" for col in _COLUMN_NAMES)


def _row_to_record(row: sqlite3.Row | tuple[object, ...]) -> CompanyRecord:
    return CompanyRecord(*row)  # type: ignore[arg-type]


def _build_filter_clause(
    statuses: list[str] | None,
    states: list[str] | None,
    table_alias: str = "",
) -> tuple[str, list[str]]:
    """Build parameterized SQL WHERE fragments for DP7 status and state filters."""
    prefix = f"{table_alias}." if table_alias else ""
    clauses: list[str] = []
    params: list[str] = []

    if statuses:
        placeholders = ", ".join("?" for _ in statuses)
        clauses.append(f"{prefix}status IN ({placeholders})")
        params.extend(statuses)

    if states:
        canonical_states = [canonical_state_name(s) for s in states if s.strip()]
        if canonical_states:
            placeholders = ", ".join("?" for _ in canonical_states)
            clauses.append(f"{prefix}state_normalized IN ({placeholders})")
            params.extend(canonical_states)

    if not clauses:
        return "", []
    return " AND " + " AND ".join(clauses), params


def _extract_query_trigrams(text: str, max_trigrams: int = 36) -> list[str]:
    """Generate unique 3-char substrings from content tokens for FTS5 trigram OR recall."""
    seen: set[str] = set()
    grams: list[str] = []

    # Prioritize content tokens (brand/sector) over legal suffixes
    tokens = [tok for tok in text.split() if tok not in STOP_TOKENS and tok != "india"]
    if not tokens:
        tokens = text.split()

    for tok in tokens:
        if len(tok) < 3:
            continue
        for idx in range(len(tok) - 2):
            gram = tok[idx : idx + 3]
            if gram not in seen:
                seen.add(gram)
                grams.append(gram)
                if len(grams) >= max_trigrams:
                    return grams
    return grams


def _prefix_upper_bound(prefix: str) -> str:
    """Compute exclusive lexicographical upper bound for an indexed LIKE/range prefix scan."""
    return prefix[:-1] + chr(ord(prefix[-1]) + 1)


class CompanySearchRepository(Protocol):
    """Port interface allowing future migration from SQLite to Postgres/OpenSearch."""

    @property
    def idf_map(self) -> dict[str, float]: ...

    @property
    def default_idf(self) -> float: ...

    @property
    def manifest(self) -> dict[str, object]: ...

    def retrieve_candidates(
        self,
        query: ClassifiedQuery,
        statuses: list[str] | None = None,
        states: list[str] | None = None,
    ) -> RetrievalResult: ...

    def health_check(self) -> dict[str, object]: ...

    def close(self) -> None: ...


class SQLiteSearchRepository:
    """Read-only, versioned-artifact SQLite repository implementing 6-channel retrieval."""

    def __init__(
        self,
        db_path: Path,
        manifest: dict[str, object] | None = None,
        broad_channel_cap: int = DEFAULT_BROAD_CHANNEL_CAP,
        query_timeout_ms: int = DEFAULT_QUERY_TIMEOUT_MS,
    ) -> None:
        self._db_path = db_path.resolve()
        self._uri = build_readonly_uri(self._db_path)
        self._manifest = manifest or {}
        self._broad_channel_cap = broad_channel_cap
        self._query_timeout_ms = query_timeout_ms
        self._local = threading.local()

        # Startup probe + load tiny IDF table once into memory
        conn = self._get_connection()
        self._capability = check_fts5_trigram_support(conn)
        idf_rows = conn.execute("SELECT token, idf FROM token_idf").fetchall()
        self._idf_map: dict[str, float] = {row[0]: float(row[1]) for row in idf_rows}
        self._default_idf: float = max(self._idf_map.values(), default=1.0)
        self._total_rows: int = int(conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0])

    @classmethod
    def from_artifacts_dir(
        cls,
        artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
        broad_channel_cap: int = DEFAULT_BROAD_CHANNEL_CAP,
        query_timeout_ms: int = DEFAULT_QUERY_TIMEOUT_MS,
    ) -> SQLiteSearchRepository:
        """Load the active versioned immutable .db artifact referenced by manifest.json."""
        manifest_path = artifacts_dir / MANIFEST_FILENAME
        if not manifest_path.is_file():
            raise FileNotFoundError(
                f"Manifest not found at {manifest_path}. "
                "Run 'python -m backend.scripts.build_index' first."
            )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        db_path = artifacts_dir / str(manifest["filename"])
        if not db_path.is_file():
            raise FileNotFoundError(f"Versioned DB artifact missing: {db_path}")
        return cls(
            db_path=db_path,
            manifest=manifest,
            broad_channel_cap=broad_channel_cap,
            query_timeout_ms=query_timeout_ms,
        )

    @property
    def idf_map(self) -> dict[str, float]:
        return self._idf_map

    @property
    def default_idf(self) -> float:
        return self._default_idf

    @property
    def manifest(self) -> dict[str, object]:
        return self._manifest

    @property
    def total_rows(self) -> int:
        return self._total_rows

    def _get_connection(self) -> sqlite3.Connection:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._uri, uri=True, check_same_thread=True)
            self._local.conn = conn
        return conn

    def _execute_with_timeout(
        self,
        conn: sqlite3.Connection,
        sql: str,
        params: list[object] | tuple[object, ...],
    ) -> list[tuple[object, ...]]:
        deadline = time.monotonic() + (self._query_timeout_ms / 1000.0)

        def _check_deadline() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn.set_progress_handler(_check_deadline, 1000)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.set_progress_handler(None, 0)

    def _merge_rows(
        self,
        target: dict[str, CompanyRecord],
        rows: list[tuple[object, ...]],
    ) -> int:
        added = 0
        for raw in rows:
            rec = _row_to_record(raw)
            if rec.company_number not in target:
                target[rec.company_number] = rec
                added += 1
        return added

    def retrieve_candidates(
        self,
        query: ClassifiedQuery,
        statuses: list[str] | None = None,
        states: list[str] | None = None,
    ) -> RetrievalResult:
        """Execute 6 isolated retrieval channels without a global LIMIT 200."""
        if query.query_type in ("empty", "invalid_characters"):
            return RetrievalResult(candidates=[], channel_counts={}, caps_hit={})

        conn = self._get_connection()
        filter_sql, filter_params = _build_filter_clause(statuses, states)
        filter_sql_c, filter_params_c = _build_filter_clause(statuses, states, table_alias="c")

        candidates: dict[str, CompanyRecord] = {}
        channel_counts: dict[str, int] = {}
        caps_hit: dict[str, bool] = {}

        # Short 1-2 char typeahead: exact prefix only (avoid noisy fuzzy/trigram matches)
        if query.query_type == "short_prefix":
            name_lo = query.norm_name
            cin_lo = query.norm_cin
            params: list[object] = [
                name_lo,
                _prefix_upper_bound(name_lo),
                name_lo,
                _prefix_upper_bound(name_lo),
                cin_lo,
                _prefix_upper_bound(cin_lo),
                *filter_params,
            ]
            sql = f"""
                SELECT {_SELECT_COLUMNS}
                FROM companies
                WHERE (
                    (norm_name >= ? AND norm_name < ?)
                    OR (norm_old_name != '' AND norm_old_name >= ? AND norm_old_name < ?)
                    OR (norm_cin >= ? AND norm_cin < ?)
                ) {filter_sql}
                ORDER BY state_normalized ASC, company_number ASC
            """
            rows = self._execute_with_timeout(conn, sql, params)
            self._merge_rows(candidates, rows)
            channel_counts["short_prefix"] = len(rows)
            return RetrievalResult(
                candidates=list(candidates.values()),
                channel_counts=channel_counts,
                caps_hit=caps_hit,
            )

        # --- Channel 1: Exact CIN lookup (unbounded) ---
        if query.norm_cin:
            cin_to_match = query.extracted_cin_token or query.norm_cin
            rows = self._execute_with_timeout(
                conn,
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM companies
                WHERE norm_cin = ? {filter_sql}
                ORDER BY state_normalized ASC, company_number ASC
                """,
                [cin_to_match, *filter_params],
            )
            self._merge_rows(candidates, rows)
            channel_counts["exact_cin"] = len(rows)

        # --- Channel 2: Exact current company-name lookup (unbounded — DP3) ---
        if query.norm_name:
            rows = self._execute_with_timeout(
                conn,
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM companies
                WHERE (norm_name = ? OR norm_core_name = ?) {filter_sql}
                ORDER BY state_normalized ASC, company_number ASC
                """,
                [query.norm_name, query.norm_core, *filter_params],
            )
            self._merge_rows(candidates, rows)
            channel_counts["exact_name"] = len(rows)

        # --- Channel 3: Exact former-name (old_name) lookup (unbounded — DP2) ---
        if query.norm_name:
            rows = self._execute_with_timeout(
                conn,
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM companies
                WHERE (norm_old_name != '' AND (norm_old_name = ? OR norm_core_old_name = ?)) {filter_sql}
                ORDER BY state_normalized ASC, company_number ASC
                """,
                [query.norm_name, query.norm_core, *filter_params],
            )
            self._merge_rows(candidates, rows)
            channel_counts["exact_old_name"] = len(rows)

        # --- Channel 4: FTS5 token-based retrieval (unicode61, per-channel cap) ---
        if query.query_type in ("name_text", "mixed_name_and_cin", "cin_partial_segment"):
            fts_terms: list[str] = []
            seen_terms: set[str] = set()
            for tok in query.norm_name.split():
                if len(tok) >= 2 and tok not in seen_terms:
                    seen_terms.add(tok)
                    escaped = escape_fts5_token(tok)
                    if escaped:
                        fts_terms.append(escaped)
            for tok in query.phonetic_tokens.split():
                if len(tok) >= 2 and tok not in seen_terms:
                    seen_terms.add(tok)
                    escaped = escape_fts5_token(tok)
                    if escaped:
                        fts_terms.append(escaped)

            if fts_terms:
                match_expr = " OR ".join(fts_terms)
                fetch_cap = self._broad_channel_cap + 1
                rows = self._execute_with_timeout(
                    conn,
                    f"""
                    SELECT {_SELECT_COLUMNS_C}
                    FROM companies_fts f
                    JOIN companies c ON c.id = f.rowid
                    WHERE companies_fts MATCH ? {filter_sql_c}
                    ORDER BY bm25(companies_fts) ASC, c.state_normalized ASC, c.company_number ASC
                    LIMIT ?
                    """,
                    [match_expr, *filter_params_c, fetch_cap],
                )
                hit_cap = len(rows) > self._broad_channel_cap
                if hit_cap:
                    rows = rows[: self._broad_channel_cap]
                self._merge_rows(candidates, rows)
                channel_counts["fts5_token"] = len(rows)
                if hit_cap:
                    caps_hit["fts5_token"] = True

        # --- Channel 5: Trigram-based fuzzy retrieval (FTS5 trigram, per-channel cap) ---
        if query.query_type in ("name_text", "mixed_name_and_cin"):
            grams = _extract_query_trigrams(query.norm_name)
            if grams:
                match_expr = " OR ".join(escape_fts5_token(g) for g in grams)
                fetch_cap = self._broad_channel_cap + 1
                rows = self._execute_with_timeout(
                    conn,
                    f"""
                    SELECT {_SELECT_COLUMNS_C}
                    FROM companies_trigram t
                    JOIN companies c ON c.id = t.rowid
                    WHERE companies_trigram MATCH ? {filter_sql_c}
                    ORDER BY bm25(companies_trigram) ASC, c.state_normalized ASC, c.company_number ASC
                    LIMIT ?
                    """,
                    [match_expr, *filter_params_c, fetch_cap],
                )
                hit_cap = len(rows) > self._broad_channel_cap
                if hit_cap:
                    rows = rows[: self._broad_channel_cap]
                self._merge_rows(candidates, rows)
                channel_counts["fts5_trigram"] = len(rows)
                if hit_cap:
                    caps_hit["fts5_trigram"] = True

        # --- Channel 6: CIN prefix & segment-based retrieval (DP6) ---
        cin_target = query.extracted_cin_token or query.norm_cin
        if cin_target and query.query_type in (
            "cin_full_or_near",
            "cin_partial_segment",
            "mixed_name_and_cin",
        ):
            cin_rows: list[tuple[object, ...]] = []
            seen_ids: set[object] = set()

            def _collect(batch: list[tuple[object, ...]]) -> None:
                for row in batch:
                    if row[0] not in seen_ids:
                        seen_ids.add(row[0])
                        cin_rows.append(row)

            # 6a. Exact 6-digit reg_no (unbounded)
            if len(cin_target) == 6 and cin_target.isdigit():
                _collect(
                    self._execute_with_timeout(
                        conn,
                        f"""
                        SELECT {_SELECT_COLUMNS} FROM companies
                        WHERE cin_reg_no = ? {filter_sql}
                        ORDER BY state_normalized ASC, company_number ASC
                        """,
                        [cin_target, *filter_params],
                    )
                )

            # 6b. Exact 5-digit NIC code, State+Year, or Year+Type segments
            if len(cin_target) == 5 and cin_target.isdigit():
                _collect(
                    self._execute_with_timeout(
                        conn,
                        f"""
                        SELECT {_SELECT_COLUMNS} FROM companies
                        WHERE cin_nic = ? {filter_sql}
                        ORDER BY state_normalized ASC, company_number ASC
                        LIMIT ?
                        """,
                        [cin_target, *filter_params, self._broad_channel_cap],
                    )
                )
            elif len(cin_target) == 6 and cin_target[:2].isalpha() and cin_target[2:].isdigit():
                _collect(
                    self._execute_with_timeout(
                        conn,
                        f"""
                        SELECT {_SELECT_COLUMNS} FROM companies
                        WHERE cin_state_year = ? {filter_sql}
                        ORDER BY state_normalized ASC, company_number ASC
                        LIMIT ?
                        """,
                        [cin_target, *filter_params, self._broad_channel_cap],
                    )
                )
            elif len(cin_target) == 7 and cin_target[:4].isdigit() and cin_target[4:].isalpha():
                _collect(
                    self._execute_with_timeout(
                        conn,
                        f"""
                        SELECT {_SELECT_COLUMNS} FROM companies
                        WHERE cin_year_type = ? {filter_sql}
                        ORDER BY state_normalized ASC, company_number ASC
                        LIMIT ?
                        """,
                        [cin_target, *filter_params, self._broad_channel_cap],
                    )
                )

            # 6c. Prefix range scan on norm_cin
            if len(cin_target) >= 4:
                prefix = cin_target[: min(len(cin_target), 12)] if query.query_type == "cin_full_or_near" else cin_target
                _collect(
                    self._execute_with_timeout(
                        conn,
                        f"""
                        SELECT {_SELECT_COLUMNS} FROM companies
                        WHERE norm_cin >= ? AND norm_cin < ? {filter_sql}
                        ORDER BY state_normalized ASC, company_number ASC
                        LIMIT ?
                        """,
                        [prefix, _prefix_upper_bound(prefix), *filter_params, self._broad_channel_cap],
                    )
                )

            # 6d. For full/near CIN typos: trigram OR over CIN + trailing 6-digit reg_no
            # ensures 1-2 edit typos anywhere (even in the first char!) are recalled
            if query.query_type == "cin_full_or_near":
                if len(cin_target) >= 6:
                    tail6 = cin_target[-6:]
                    if tail6.isdigit():
                        _collect(
                            self._execute_with_timeout(
                                conn,
                                f"""
                                SELECT {_SELECT_COLUMNS} FROM companies
                                WHERE cin_reg_no = ? {filter_sql}
                                ORDER BY state_normalized ASC, company_number ASC
                                """,
                                [tail6, *filter_params],
                            )
                        )
                cin_grams = _extract_query_trigrams(cin_target, max_trigrams=19)
                if cin_grams:
                    match_expr = " OR ".join(escape_fts5_token(g) for g in cin_grams)
                    _collect(
                        self._execute_with_timeout(
                            conn,
                            f"""
                            SELECT {_SELECT_COLUMNS_C}
                            FROM companies_trigram t
                            JOIN companies c ON c.id = t.rowid
                            WHERE companies_trigram MATCH ? {filter_sql_c}
                            ORDER BY bm25(companies_trigram) ASC, c.state_normalized ASC, c.company_number ASC
                            LIMIT ?
                            """,
                            [match_expr, *filter_params_c, self._broad_channel_cap],
                        )
                    )
                # Keep only structurally valid CIN rows for DP6 safety
                cin_rows = [row for row in cin_rows if CIN_REGEX.match(str(row[1]))]

            self._merge_rows(candidates, cin_rows)
            channel_counts["cin_prefix_segment"] = len(cin_rows)

        return RetrievalResult(
            candidates=list(candidates.values()),
            channel_counts=channel_counts,
            caps_hit=caps_hit,
        )

    def health_check(self) -> dict[str, object]:
        """Verify DB readability, FTS5 trigram support, and active artifact metadata."""
        conn = self._get_connection()
        row_count = int(conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0])
        return {
            "status": "ok",
            "db_filename": self._db_path.name,
            "version": self._manifest.get("version", "unknown"),
            "row_count": row_count,
            "sqlite_version": self._capability["sqlite_version"],
            "trigram_tokenizer": self._capability["trigram_tokenizer"],
        }

    def close(self) -> None:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None
