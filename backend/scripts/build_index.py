"""Offline builder producing versioned, immutable SQLite FTS5+trigram artifacts.

Usage (from repository root):
    python -m backend.scripts.build_index
    python -m backend.scripts.build_index --csv data/companies.csv --out backend/artifacts
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sqlite3
import stat
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Allow running directly (`python build_index.py`) from inside backend/scripts
_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from backend.app.config import (
    DEFAULT_ARTIFACTS_DIR,
    DEFAULT_CSV_PATH,
    MANIFEST_FILENAME,
    SCHEMA_VERSION,
)
from backend.app.db_schema import (
    build_readonly_uri,
    check_fts5_trigram_support,
    create_schema,
    escape_fts5_token,
    populate_fts_indexes,
)
from backend.app.normalization import (
    build_phonetic_tokens,
    canonical_state_name,
    extract_core_name,
    format_indian_capital,
    normalize_basic,
    normalize_name,
    parse_valid_cin,
    status_tone,
    tokenize_content,
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_and_prepare_rows(csv_path: Path) -> tuple[list[dict[str, Any]], Counter[str]]:
    """Read CSV, validate structurally valid CINs (DP6), normalize fields, and count token DF."""
    if not csv_path.is_file():
        raise FileNotFoundError(f"Source CSV not found: {csv_path}")

    rows: list[dict[str, Any]] = []
    doc_freq: Counter[str] = Counter()
    seen_cins: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        required_cols = {
            "company_number",
            "name",
            "old_name",
            "state",
            "incorporated",
            "status",
            "paid_up_capital_inr",
        }
        missing = required_cols - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV is missing required columns: {sorted(missing)}")

        for row_idx, raw in enumerate(reader, start=2):
            company_number = normalize_basic(raw["company_number"]).upper()
            parsed_cin = parse_valid_cin(company_number)
            if parsed_cin is None:
                raise ValueError(
                    f"Row {row_idx}: invalid CIN '{raw['company_number']}' "
                    "(DP6 requires structurally valid 21-char CINs)."
                )
            if parsed_cin.normalized in seen_cins:
                raise ValueError(f"Row {row_idx}: duplicate CIN '{parsed_cin.normalized}'.")
            seen_cins.add(parsed_cin.normalized)

            name = normalize_basic(raw["name"])
            if not name:
                raise ValueError(f"Row {row_idx}: empty company name.")
            old_name = normalize_basic(raw["old_name"])

            state = normalize_basic(raw["state"])
            state_norm = canonical_state_name(state)
            incorporated = normalize_basic(raw["incorporated"])
            incorp_year = int(incorporated[:4])
            status = normalize_basic(raw["status"])
            capital_inr = int(normalize_basic(raw["paid_up_capital_inr"]))

            norm_name, name_cls = normalize_name(name)
            norm_old, old_cls = normalize_name(old_name) if old_name else ("", "NONE")
            core_name = extract_core_name(norm_name)
            core_old = extract_core_name(norm_old) if norm_old else ""
            phon_name = build_phonetic_tokens(norm_name)
            phon_old = build_phonetic_tokens(norm_old) if norm_old else ""

            row_tokens = set(tokenize_content(norm_name))
            if norm_old:
                row_tokens.update(tokenize_content(norm_old))
            for tok in row_tokens:
                doc_freq[tok] += 1

            rows.append(
                {
                    "id": len(rows) + 1,
                    "company_number": parsed_cin.normalized,
                    "name": name,
                    "old_name": old_name,
                    "state": state,
                    "state_normalized": state_norm,
                    "incorporated": incorporated,
                    "incorporated_year": incorp_year,
                    "status": status,
                    "status_tone": status_tone(status),
                    "paid_up_capital_inr": capital_inr,
                    "capital_display": format_indian_capital(capital_inr),
                    "norm_cin": parsed_cin.normalized,
                    "norm_name": norm_name,
                    "norm_old_name": norm_old,
                    "norm_core_name": core_name,
                    "norm_core_old_name": core_old,
                    "name_entity_class": name_cls,
                    "old_name_entity_class": old_cls,
                    "phonetic_tokens_name": phon_name,
                    "phonetic_tokens_old": phon_old,
                    "cin_listing_flag": parsed_cin.listing_flag,
                    "cin_nic": parsed_cin.nic_code,
                    "cin_roc": parsed_cin.roc_code,
                    "cin_year": parsed_cin.incorp_year,
                    "cin_entity_type": parsed_cin.entity_type,
                    "cin_reg_no": parsed_cin.reg_no,
                    "cin_state_year": parsed_cin.state_year,
                    "cin_year_type": parsed_cin.year_type,
                }
            )

    if not rows:
        raise ValueError(f"CSV contains no data rows: {csv_path}")

    return rows, doc_freq


def _verify_built_db(db_path: Path, expected_rows: int, sample_row: dict[str, Any]) -> dict[str, Any]:
    """Verify integrity, row counts, and all 6 retrieval channels on the read-only artifact."""
    uri = build_readonly_uri(db_path)
    conn = sqlite3.connect(uri, uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {integrity}")

        actual_rows = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        if actual_rows != expected_rows:
            raise RuntimeError(f"Row count mismatch: expected {expected_rows}, got {actual_rows}")

        # Verify all 6 retrieval channels return the sample row
        ch1 = conn.execute(
            "SELECT 1 FROM companies WHERE norm_cin = ?",
            (sample_row["norm_cin"],),
        ).fetchone()
        ch2 = conn.execute(
            "SELECT 1 FROM companies WHERE norm_name = ?",
            (sample_row["norm_name"],),
        ).fetchone()
        old_sample = conn.execute(
            "SELECT norm_old_name FROM companies WHERE norm_old_name != '' LIMIT 1"
        ).fetchone()
        ch3 = (
            conn.execute(
                "SELECT 1 FROM companies WHERE norm_old_name = ?",
                (old_sample[0],),
            ).fetchone()
            if old_sample
            else (1,)
        )
        first_token = sample_row["norm_name"].split()[0]
        ch4 = conn.execute(
            "SELECT rowid FROM companies_fts WHERE companies_fts MATCH ? LIMIT 1",
            (escape_fts5_token(first_token),),
        ).fetchone()
        ch5 = conn.execute(
            "SELECT rowid FROM companies_trigram WHERE companies_trigram MATCH ? LIMIT 1",
            (escape_fts5_token(first_token[:4]),),
        ).fetchone()
        ch6 = conn.execute(
            "SELECT 1 FROM companies WHERE cin_reg_no = ?",
            (sample_row["cin_reg_no"],),
        ).fetchone()

        checks = {
            "integrity_check": integrity,
            "row_count": actual_rows,
            "channel_exact_cin": bool(ch1),
            "channel_exact_name": bool(ch2),
            "channel_exact_old_name": bool(ch3),
            "channel_fts5_token": bool(ch4),
            "channel_fts5_trigram": bool(ch5),
            "channel_cin_segment": bool(ch6),
        }
        if not all(
            checks[k]
            for k in (
                "channel_exact_cin",
                "channel_exact_name",
                "channel_exact_old_name",
                "channel_fts5_token",
                "channel_fts5_trigram",
                "channel_cin_segment",
            )
        ):
            raise RuntimeError(f"Smoke query checks failed: {checks}")
        return checks
    finally:
        conn.close()


def build_versioned_index(
    csv_path: Path = DEFAULT_CSV_PATH,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
) -> dict[str, Any]:
    """Build a new immutable, versioned SQLite artifact and atomically update manifest.json."""
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    rows, doc_freq = _load_and_prepare_rows(csv_path)
    total_docs = len(rows)
    built_at = datetime.now(timezone.utc)
    date_tag = built_at.strftime("%Y%m%d")

    staging_path = artifacts_dir / f".staging-{os.getpid()}.db"
    if staging_path.exists():
        staging_path.unlink()

    conn = sqlite3.connect(str(staging_path))
    try:
        cap_info = check_fts5_trigram_support(conn)
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        create_schema(conn)

        columns = list(rows[0].keys())
        placeholders = ", ".join("?" for _ in columns)
        col_sql = ", ".join(columns)
        conn.executemany(
            f"INSERT INTO companies ({col_sql}) VALUES ({placeholders})",
            [tuple(row[col] for col in columns) for row in rows],
        )

        idf_rows = [
            (tok, df, math.log((total_docs + 1.0) / (df + 1.0)) + 1.0)
            for tok, df in sorted(doc_freq.items())
        ]
        conn.executemany(
            "INSERT INTO token_idf (token, doc_freq, idf) VALUES (?, ?, ?)",
            idf_rows,
        )

        populate_fts_indexes(conn)

        meta_entries = [
            ("schema_version", SCHEMA_VERSION),
            ("row_count", str(total_docs)),
            ("token_count", str(len(idf_rows))),
            ("sqlite_version", str(cap_info["sqlite_version"])),
            ("built_at", built_at.isoformat()),
            ("source_csv_sha256", _sha256_file(csv_path)),
        ]
        conn.executemany("INSERT INTO metadata (key, value) VALUES (?, ?)", meta_entries)
        conn.execute("ANALYZE")
        conn.commit()
        conn.execute("VACUUM")
    except Exception:
        conn.close()
        if staging_path.exists():
            staging_path.unlink()
        raise
    else:
        conn.close()

    # Finalize immutable versioned filename using content hash (never overwrite an existing live DB)
    db_sha256 = _sha256_file(staging_path)
    version = f"{date_tag}-{db_sha256[:12]}"
    final_filename = f"companies-{version}.db"
    final_path = artifacts_dir / final_filename

    if not final_path.exists():
        os.replace(staging_path, final_path)
        # Mark read-only (0444) so runtime processes cannot mutate the artifact
        try:
            os.chmod(final_path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        except OSError:
            pass
    else:
        staging_path.unlink()

    checks = _verify_built_db(final_path, total_docs, rows[0])

    manifest = {
        "version": version,
        "filename": final_filename,
        "sha256": db_sha256,
        "size_bytes": final_path.stat().st_size,
        "row_count": total_docs,
        "token_count": len(doc_freq),
        "schema_version": SCHEMA_VERSION,
        "sqlite_version": cap_info["sqlite_version"],
        "built_at": built_at.isoformat(),
        "source_csv_sha256": _sha256_file(csv_path),
        "verification": checks,
    }

    manifest_path = artifacts_dir / MANIFEST_FILENAME
    manifest_tmp = artifacts_dir / f".manifest-{os.getpid()}.tmp"
    manifest_tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(manifest_tmp, manifest_path)

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a versioned immutable SQLite FTS5+trigram search index."
    )
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH, help="Path to companies CSV")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_ARTIFACTS_DIR,
        help="Output directory for versioned .db artifact and manifest.json",
    )
    args = parser.parse_args()
    manifest = build_versioned_index(csv_path=args.csv, artifacts_dir=args.out)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
