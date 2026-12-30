"""Query normalization, DP5 truncation, and query-type classification."""

from __future__ import annotations

import re

from backend.app.config import MAX_QUERY_LENGTH
from backend.app.models import ClassifiedQuery
from backend.app.normalization import (
    build_phonetic_tokens,
    extract_core_name,
    normalize_basic,
    normalize_cin,
    normalize_name,
    parse_valid_cin,
    truncate_at_word_boundary,
)

# Patterns for CIN & partial CIN detection
_MISSING_PREFIX_CIN_RE = re.compile(r"^\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}$")
_ALNUM_CIN_LIKE_RE = re.compile(r"^[A-Z0-9]{18,23}$")
_DIGITS_ONLY_RE = re.compile(r"^\d{4,}$")
_STATE_YEAR_RE = re.compile(r"^[A-Z]{2}\d{4}$")
_YEAR_TYPE_RE = re.compile(r"^\d{4}(?:PTC|PLC|LLP|OPC)$")
_TYPE_FRAGMENT_RE = re.compile(r"^(?:PTC|PLC)\d{1,6}$")
_HAS_ALNUM_RE = re.compile(r"[A-Za-z0-9]")
_EMBEDDED_CIN_TOKEN_RE = re.compile(r"\b(?:[UL]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}|\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\b", re.IGNORECASE)

# Common OCR confusable substitutions when comparing CIN-like strings
_OCR_NORMALIZE_TABLE = str.maketrans(
    {
        "O": "0",
        "I": "1",
        "L": "1",
        "S": "5",
        "B": "8",
    }
)


def normalize_cin_ocr(text: str) -> str:
    """Normalize common OCR confusable characters (O/0, I/L/1, S/5, B/8) in a CIN candidate."""
    return normalize_cin(text).translate(_OCR_NORMALIZE_TABLE)


def _looks_like_cin_body(norm_cin: str) -> bool:
    """Return True if a compact alphanumeric string resembles a full/near-full Indian CIN."""
    if not _ALNUM_CIN_LIKE_RE.match(norm_cin):
        return False
    digit_count = sum(ch.isdigit() for ch in norm_cin)
    alpha_count = sum(ch.isalpha() for ch in norm_cin)
    return digit_count >= 10 and alpha_count >= 3


def classify_query(raw_query: str | None) -> ClassifiedQuery:
    """Preserve original_query verbatim, apply DP5 truncation, normalize, and classify."""
    original = raw_query if raw_query is not None else ""
    basic = normalize_basic(original)

    if not basic:
        return ClassifiedQuery(
            original_query=original,
            executed_query="",
            norm_name="",
            norm_core="",
            entity_class="NONE",
            norm_cin="",
            phonetic_tokens="",
            query_type="empty",
            truncated=False,
            original_length=len(original),
        )

    executed, was_truncated = truncate_at_word_boundary(basic, max_length=MAX_QUERY_LENGTH)

    if not _HAS_ALNUM_RE.search(executed):
        return ClassifiedQuery(
            original_query=original,
            executed_query=executed,
            norm_name="",
            norm_core="",
            entity_class="NONE",
            norm_cin="",
            phonetic_tokens="",
            query_type="invalid_characters",
            truncated=was_truncated,
            original_length=len(basic),
        )

    norm_name, entity_class = normalize_name(executed)
    norm_core = extract_core_name(norm_name)
    norm_cin = normalize_cin(executed)
    phon_tokens = build_phonetic_tokens(norm_name)

    if len(norm_name) <= 2 and len(norm_cin) <= 2:
        return ClassifiedQuery(
            original_query=original,
            executed_query=executed,
            norm_name=norm_name,
            norm_core=norm_core,
            entity_class=entity_class,
            norm_cin=norm_cin,
            phonetic_tokens=phon_tokens,
            query_type="short_prefix",
            truncated=was_truncated,
            original_length=len(basic),
        )

    # Check for full or near-full CIN (exact, missing leading U/L, OCR-corrupted, or 1-2 edit typo)
    if (
        parse_valid_cin(norm_cin) is not None
        or _MISSING_PREFIX_CIN_RE.match(norm_cin) is not None
        or _looks_like_cin_body(norm_cin)
    ):
        return ClassifiedQuery(
            original_query=original,
            executed_query=executed,
            norm_name=norm_name,
            norm_core=norm_core,
            entity_class=entity_class,
            norm_cin=norm_cin,
            phonetic_tokens=phon_tokens,
            query_type="cin_full_or_near",
            truncated=was_truncated,
            original_length=len(basic),
            extracted_cin_token=norm_cin,
        )

    # Check for mixed name + embedded CIN paste
    embedded_match = _EMBEDDED_CIN_TOKEN_RE.search(executed)
    if embedded_match and len(executed.split()) > 1:
        extracted = normalize_cin(embedded_match.group(0))
        remaining = normalize_basic(
            executed[: embedded_match.start()] + " " + executed[embedded_match.end() :]
        )
        rem_norm, rem_cls = normalize_name(remaining)
        return ClassifiedQuery(
            original_query=original,
            executed_query=executed,
            norm_name=rem_norm or norm_name,
            norm_core=extract_core_name(rem_norm) if rem_norm else norm_core,
            entity_class=rem_cls if rem_norm else entity_class,
            norm_cin=extracted,
            phonetic_tokens=build_phonetic_tokens(rem_norm) if rem_norm else phon_tokens,
            query_type="mixed_name_and_cin",
            truncated=was_truncated,
            original_length=len(basic),
            extracted_cin_token=extracted,
            remaining_name_query=remaining,
        )

    # Check for partial CIN segments (6-digit reg no, 5-digit NIC, 4-digit year, State+Year, Year+Type)
    if (
        _DIGITS_ONLY_RE.match(norm_cin)
        or _STATE_YEAR_RE.match(norm_cin)
        or _YEAR_TYPE_RE.match(norm_cin)
        or _TYPE_FRAGMENT_RE.match(norm_cin)
        or (norm_cin.startswith(("U", "L")) and len(norm_cin) >= 5 and any(ch.isdigit() for ch in norm_cin))
    ):
        return ClassifiedQuery(
            original_query=original,
            executed_query=executed,
            norm_name=norm_name,
            norm_core=norm_core,
            entity_class=entity_class,
            norm_cin=norm_cin,
            phonetic_tokens=phon_tokens,
            query_type="cin_partial_segment",
            truncated=was_truncated,
            original_length=len(basic),
        )

    return ClassifiedQuery(
        original_query=original,
        executed_query=executed,
        norm_name=norm_name,
        norm_core=norm_core,
        entity_class=entity_class,
        norm_cin=norm_cin,
        phonetic_tokens=phon_tokens,
        query_type="name_text",
        truncated=was_truncated,
        original_length=len(basic),
    )
