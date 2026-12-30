"""Unit tests for deterministic normalization, CIN validation, and UX helpers."""

from __future__ import annotations

from backend.app.normalization import (
    build_phonetic_tokens,
    canonical_state_name,
    extract_core_name,
    format_indian_capital,
    normalize_cin,
    normalize_name,
    parse_valid_cin,
    phonetic_skeleton,
    truncate_at_word_boundary,
)


def test_normalize_name_canonicalizes_suffixes_and_honorifics() -> None:
    norm, cls = normalize_name("M/s. Everline Foods Pvt. Ltd.")
    assert norm == "everline foods private limited"
    assert cls == "PTC"

    norm2, cls2 = normalize_name("Everline Foods Private Limited")
    assert norm2 == norm
    assert cls2 == "PTC"

    norm3, cls3 = normalize_name("Bluepeak Infra (India) Ltd.")
    assert norm3 == "bluepeak infra india limited"
    assert cls3 == "PLC"


def test_extract_core_name_strips_suffix_and_non_initial_india() -> None:
    norm, _ = normalize_name("Orchidale Electricals (India) Private Limited")
    assert extract_core_name(norm) == "orchidale electricals"

    # Leading 'India' must be preserved
    norm_lead, _ = normalize_name("India Logistics Private Limited")
    assert extract_core_name(norm_lead) == "india logistics"


def test_parse_valid_cin_enforces_strict_structure() -> None:
    parsed = parse_valid_cin("u63241 up 2023 ptc 100000")
    assert parsed is not None
    assert parsed.normalized == "U63241UP2023PTC100000"
    assert parsed.listing_flag == "U"
    assert parsed.nic_code == "63241"
    assert parsed.roc_code == "UP"
    assert parsed.incorp_year == "2023"
    assert parsed.entity_type == "PTC"
    assert parsed.reg_no == "100000"
    assert parsed.state_year == "UP2023"
    assert parsed.year_type == "2023PTC"

    # Structurally invalid CINs must be rejected (DP6)
    assert parse_valid_cin("U63241UP2023PTC10000") is None
    assert parse_valid_cin("X63241UP2023PTC100000") is None
    assert parse_valid_cin("63241UP2023PTC100000") is None
    assert normalize_cin(" u63241-up-2023-ptc-100000 ") == "U63241UP2023PTC100000"


def test_phonetic_skeleton_aligns_common_spelling_variants() -> None:
    assert phonetic_skeleton("Kaveriya") == phonetic_skeleton("Kaveria")
    assert phonetic_skeleton("Vasundhra") == phonetic_skeleton("Vasundhara")
    tokens = build_phonetic_tokens("vasundhra trading private limited")
    assert "private" not in tokens
    assert "limited" not in tokens
    assert len(tokens.split()) == 2


def test_canonical_state_name_and_capital_formatting() -> None:
    assert canonical_state_name("MH") == "Maharashtra"
    assert canonical_state_name("tg") == "Telangana"
    assert canonical_state_name("west bengal") == "West Bengal"

    assert format_indian_capital(42_900_000) == "₹4.29 Cr"
    assert format_indian_capital(8_300_000) == "₹83.00 L"
    assert format_indian_capital(200_000) == "₹2.00 L"


def test_truncate_at_word_boundary() -> None:
    short_text, truncated = truncate_at_word_boundary("Bluepeak Infra Limited", max_length=120)
    assert short_text == "Bluepeak Infra Limited"
    assert truncated is False

    long_text = " ".join(["Company"] * 25)  # 199 chars
    result, truncated = truncate_at_word_boundary(long_text, max_length=120)
    assert truncated is True
    assert len(result) <= 120
    assert result.endswith("Company")
