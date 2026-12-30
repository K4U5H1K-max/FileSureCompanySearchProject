"""Centralized configuration, thresholds, and domain mappings for FileSure search."""

from __future__ import annotations

import re
from pathlib import Path

# Paths resolved relative to the repository root: <repo>/backend/app/config.py
BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_CSV_PATH = REPO_ROOT / "data" / "companies.csv"
DEFAULT_ARTIFACTS_DIR = BACKEND_DIR / "artifacts"
MANIFEST_FILENAME = "manifest.json"
SCHEMA_VERSION = "1.0.0"

# SQLite FTS5 trigram minimum supported version
MIN_SQLITE_VERSION: tuple[int, int, int] = (3, 34, 0)

# Input validation & truncation limits (DP5)
MAX_QUERY_LENGTH = 120
MAX_RAW_QUERY_LENGTH = 2000

# Similarity thresholds (DP4 — Balanced)
RESULT_SCORE_THRESHOLD = 0.450
SUGGESTION_SCORE_THRESHOLD = 0.350

# Canonical CIN regex (DP6 — only structurally valid 21-char CINs)
CIN_REGEX = re.compile(r"^([UL])(\d{5})([A-Z]{2})(\d{4})([A-Z]{3})(\d{6})$")

# Matched field sort precedence (DP2 — lower value sorts first)
MATCHED_FIELD_RANK: dict[str, int] = {
    "company_number": 0,
    "name": 1,
    "old_name": 2,
}

# Status display tone mapping for client UX (mobile & laptop)
STATUS_TONE_MAP: dict[str, str] = {
    "Active": "positive",
    "Amalgamated": "info",
    "Under Liquidation": "warning",
    "Strike Off": "danger",
}

VALID_STATUSES: tuple[str, ...] = tuple(STATUS_TONE_MAP.keys())

# RoC 2-letter state code <-> canonical full Indian state/UT name
ROC_CODE_TO_STATE: dict[str, str] = {
    "AN": "Andaman and Nicobar Islands",
    "AP": "Andhra Pradesh",
    "AR": "Arunachal Pradesh",
    "AS": "Assam",
    "BR": "Bihar",
    "CH": "Chandigarh",
    "CG": "Chhattisgarh",
    "DD": "Daman and Diu",
    "DL": "Delhi",
    "DN": "Dadra and Nagar Haveli",
    "GA": "Goa",
    "GJ": "Gujarat",
    "HP": "Himachal Pradesh",
    "HR": "Haryana",
    "JH": "Jharkhand",
    "JK": "Jammu and Kashmir",
    "KA": "Karnataka",
    "KL": "Kerala",
    "LA": "Ladakh",
    "LD": "Lakshadweep",
    "MH": "Maharashtra",
    "ML": "Meghalaya",
    "MN": "Manipur",
    "MP": "Madhya Pradesh",
    "MZ": "Mizoram",
    "NL": "Nagaland",
    "OD": "Odisha",
    "OR": "Odisha",
    "PB": "Punjab",
    "PY": "Puducherry",
    "RJ": "Rajasthan",
    "SK": "Sikkim",
    "TG": "Telangana",
    "TN": "Tamil Nadu",
    "TR": "Tripura",
    "TS": "Telangana",
    "UK": "Uttarakhand",
    "UP": "Uttar Pradesh",
    "WB": "West Bengal",
}

STATE_NAME_LOWER_TO_CANONICAL: dict[str, str] = {
    name.casefold(): name for name in ROC_CODE_TO_STATE.values()
}

# Tokens excluded from phonetic indexing & core-name matching
STOP_TOKENS: frozenset[str] = frozenset(
    {
        "private",
        "limited",
        "pvt",
        "ltd",
        "llp",
        "opc",
        "company",
        "co",
        "and",
        "of",
        "the",
    }
)
