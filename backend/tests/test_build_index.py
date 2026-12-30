"""Integration tests for the offline versioned SQLite FTS5+trigram builder."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from backend.app.config import DEFAULT_CSV_PATH, MANIFEST_FILENAME
from backend.app.db_schema import (
    build_readonly_uri,
    check_fts5_trigram_support,
    escape_fts5_token,
)
from backend.scripts.build_index import build_versioned_index


def test_fts5_trigram_support_probe() -> None:
    conn = sqlite3.connect(":memory:")
    try:
        info = check_fts5_trigram_support(conn)
        assert info["trigram_tokenizer"] is True
    finally:
        conn.close()


def test_escape_fts5_token_neutralizes_operators() -> None:
    assert escape_fts5_token('foo"bar') == '"foo""bar"'
    assert escape_fts5_token("NEAR") == '"NEAR"'
    assert escape_fts5_token("   ") == ""


def test_build_versioned_index_creates_immutable_artifact_and_manifest(tmp_path: Path) -> None:
    manifest = build_versioned_index(csv_path=DEFAULT_CSV_PATH, artifacts_dir=tmp_path)

    assert manifest["row_count"] == 600
    assert manifest["verification"]["integrity_check"] == "ok"
    assert all(
        manifest["verification"][key] is True
        for key in (
            "channel_exact_cin",
            "channel_exact_name",
            "channel_exact_old_name",
            "channel_fts5_token",
            "channel_fts5_trigram",
            "channel_cin_segment",
        )
    )

    artifact_path = tmp_path / manifest["filename"]
    manifest_path = tmp_path / MANIFEST_FILENAME
    assert artifact_path.is_file()
    assert manifest_path.is_file()
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["version"] == manifest["version"]

    # Confirm runtime read-only immutable access rejects writes
    conn = sqlite3.connect(build_readonly_uri(artifact_path), uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 600
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM companies WHERE id = 1")
    finally:
        conn.close()
