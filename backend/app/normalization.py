"""Deterministic text normalization, CIN parsing, phonetic skeletons, and UX formatters."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from backend.app.config import (
    CIN_REGEX,
    MAX_QUERY_LENGTH,
    ROC_CODE_TO_STATE,
    STATE_NAME_LOWER_TO_CANONICAL,
    STATUS_TONE_MAP,
    STOP_TOKENS,
)

# Zero-width & control characters to strip during basic normalization
_CONTROL_OR_ZW_RE = re.compile(r"[\u0000-\u001F\u007F-\u009F\u200B-\u200F\u202A-\u202E\uFEFF]")
_MULTISPACE_RE = re.compile(r"\s+")
_LEADING_HONORIFIC_RE = re.compile(r"^(?:m\s*/\s*s\.?|ms\.?)\s+")
_PUNCT_TO_SPACE_RE = re.compile(r"[.,/\\\-_()\[\]{}:;\"'`]+")
_NON_ALNUM_SPACE_RE = re.compile(r"[^a-z0-9\s]+")
_CIN_STRIP_RE = re.compile(r"[\s\-_]+")

# Canonical suffix rules applied in order at token boundary
_SUFFIX_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\b(?:pvt|private|p)\s+(?:ltd|limited)\b$"), "private limited", "PTC"),
    (re.compile(r"\b(?:ltd|limited)\b$"), "limited", "PLC"),
    (re.compile(r"\bl\s+l\s+p\b$"), "llp", "LLP"),
    (re.compile(r"\bllp\b$"), "llp", "LLP"),
    (re.compile(r"\bopc\b$"), "opc", "OPC"),
)

_TRAILING_SUFFIX_STRIP_RE = re.compile(
    r"\s*(?:\bprivate\s+limited\b|\blimited\b|\bllp\b|\bopc\b)$"
)

_DASH_TRANSLATION = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201C": '"',
        "\u201D": '"',
    }
)


@dataclass(frozen=True, slots=True)
class ParsedCIN:
    """Structured components of a valid 21-character Indian CIN."""

    normalized: str
    listing_flag: str
    nic_code: str
    roc_code: str
    incorp_year: str
    entity_type: str
    reg_no: str

    @property
    def state_year(self) -> str:
        return f"{self.roc_code}{self.incorp_year}"

    @property
    def year_type(self) -> str:
        return f"{self.incorp_year}{self.entity_type}"


def normalize_basic(text: str) -> str:
    """Apply Unicode NFKC, strip control/zero-width chars, normalize quotes/dashes, collapse spaces."""
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFKC", text).translate(_DASH_TRANSLATION)
    cleaned = _CONTROL_OR_ZW_RE.sub("", cleaned)
    return _MULTISPACE_RE.sub(" ", cleaned).strip()


def normalize_name(text: str) -> tuple[str, str]:
    """Return (canonical_normalized_name, entity_class).

    Entity class is one of 'PTC', 'PLC', 'LLP', 'OPC', or 'NONE'.
    """
    basic = normalize_basic(text).lower()
    if not basic:
        return "", "NONE"

    basic = _LEADING_HONORIFIC_RE.sub("", basic)
    basic = basic.replace("&", " and ")
    basic = _PUNCT_TO_SPACE_RE.sub(" ", basic)
    basic = _NON_ALNUM_SPACE_RE.sub("", basic)
    basic = _MULTISPACE_RE.sub(" ", basic).strip()

    entity_class = "NONE"
    for pattern, replacement, cls in _SUFFIX_PATTERNS:
        if pattern.search(basic):
            basic = pattern.sub(replacement, basic)
            entity_class = cls
            break

    return _MULTISPACE_RE.sub(" ", basic).strip(), entity_class


def extract_core_name(norm_name: str) -> str:
    """Strip trailing legal suffix and non-initial 'india' modifier from a normalized name."""
    if not norm_name:
        return ""
    core = _TRAILING_SUFFIX_STRIP_RE.sub("", norm_name).strip()
    tokens = core.split()
    if len(tokens) > 1:
        # Strip non-initial 'india' so 'Orchidale Electricals (India)' matches 'Orchidale Electricals'
        kept = [tokens[0]] + [tok for tok in tokens[1:] if tok != "india"]
        core = " ".join(kept)
    return core.strip()


def normalize_cin(text: str) -> str:
    """Remove spaces/hyphens/underscores and uppercase for CIN comparison."""
    basic = normalize_basic(text)
    if not basic:
        return ""
    return _CIN_STRIP_RE.sub("", basic).upper()


def parse_valid_cin(text: str) -> ParsedCIN | None:
    """Strictly parse a structurally valid 21-character Indian CIN (DP6)."""
    norm = normalize_cin(text)
    match = CIN_REGEX.match(norm)
    if not match:
        return None
    listing_flag, nic_code, roc_code, incorp_year, entity_type, reg_no = match.groups()
    return ParsedCIN(
        normalized=norm,
        listing_flag=listing_flag,
        nic_code=nic_code,
        roc_code=roc_code,
        incorp_year=incorp_year,
        entity_type=entity_type,
        reg_no=reg_no,
    )


def phonetic_skeleton(token: str) -> str:
    """Compute a lightweight consonant skeleton tuned for Indian English company names."""
    tok = token.lower().strip()
    if not tok:
        return ""

    # Common multi-char substitutions
    tok = (
        tok.replace("ph", "f")
        .replace("sh", "s")
        .replace("zh", "j")
        .replace("ch", "c")
        .replace("kh", "k")
        .replace("gh", "g")
        .replace("bh", "b")
        .replace("dh", "d")
        .replace("th", "t")
        .replace("ck", "k")
        .replace("qu", "k")
    )
    # Single-char normalizations
    tok = tok.translate(
        str.maketrans(
            {
                "w": "v",
                "q": "k",
                "c": "k",
                "z": "s",
                "y": "i",
            }
        )
    )

    first = tok[0]
    rest = [ch for ch in tok[1:] if ch not in "aeiou"]
    collapsed: list[str] = [first]
    for ch in rest:
        if ch != collapsed[-1]:
            collapsed.append(ch)
    return "".join(collapsed)


def build_phonetic_tokens(norm_name: str) -> str:
    """Return space-joined phonetic skeletons for content tokens (excluding stop/legal tokens)."""
    if not norm_name:
        return ""
    skeletons: list[str] = []
    for tok in norm_name.split():
        if tok in STOP_TOKENS or tok == "india" or len(tok) < 3:
            continue
        skel = phonetic_skeleton(tok)
        if skel and skel not in skeletons:
            skeletons.append(skel)
    return " ".join(skeletons)


def tokenize_content(norm_name: str) -> list[str]:
    """Extract tokens used for IDF computation and token-level scoring."""
    return [tok for tok in norm_name.split() if tok]


def canonical_state_name(state_or_code: str) -> str:
    """Resolve a 2-letter RoC code or state name to its canonical full state name."""
    cleaned = normalize_basic(state_or_code)
    if not cleaned:
        return ""
    upper = cleaned.upper()
    if upper in ROC_CODE_TO_STATE:
        return ROC_CODE_TO_STATE[upper]
    lower = cleaned.casefold()
    return STATE_NAME_LOWER_TO_CANONICAL.get(lower, cleaned)


def format_indian_capital(amount_inr: int) -> str:
    """Format INR paid-up capital concisely for phone & laptop display."""
    if amount_inr >= 10_000_000:
        return f"₹{amount_inr / 10_000_000:.2f} Cr"
    if amount_inr >= 100_000:
        return f"₹{amount_inr / 100_000:.2f} L"
    return f"₹{amount_inr:,}"


def status_tone(status: str) -> str:
    """Return semantic UI tone for a company status string."""
    return STATUS_TONE_MAP.get(status, "neutral")


def truncate_at_word_boundary(text: str, max_length: int = MAX_QUERY_LENGTH) -> tuple[str, bool]:
    """Truncate normalized text cleanly at a word boundary (DP5).

    Returns (result_text, was_truncated).
    """
    if len(text) <= max_length:
        return text, False
    candidate = text[:max_length]
    last_space = candidate.rfind(" ")
    if last_space > max_length // 2:
        return candidate[:last_space].rstrip(), True
    return candidate.rstrip(), True
