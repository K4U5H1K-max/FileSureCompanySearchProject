"""Stage 2 multi-signal similarity reranker implementing DP2, DP3, DP4, and DP6.

Multi-Signal Fuzzy Formulation (`R_fuzzy` in [0.0, 1.0]):
    R_fuzzy = 0.32 * idf_token_sim
            + 0.28 * token_sort_sim
            + 0.18 * jaro_winkler_sim
            + 0.14 * trigram_cosine
            + 0.08 * phonetic_token_sim

Scaling into strictly non-overlapping monotonic tiers:
    Tier 1 (1.000)          : Exact CIN (verified) OR exact raw current name
    Tier 2 (0.990)          : Canonical current name (Pvt Ltd <-> Private Limited, etc.)
    Tier 3 (0.945 - 0.955)  : Exact (0.955) / canonical (0.945) old_name; missing U/L CIN (0.950)
    Tier 4 (0.895 - 0.930)  : norm_core current name (0.930 / 0.910 suffix mismatch),
                              OCR-only CIN (0.925), 1-edit CIN typo (0.920),
                              norm_core old_name (0.900 / 0.895 suffix mismatch)
    Tier 5 (0.830 - 0.890)  : Prefix on name (0.860-0.890), CIN prefix (0.865-0.890),
                              6-digit reg_no (0.850), old_name prefix (0.835-0.855),
                              2-edit CIN typo (0.830)
    Tier 6 (0.450 - 0.825)  : Fuzzy current name (0.825 * R_fuzzy),
                              Fuzzy old_name (0.94 * 0.825 * R_fuzzy, max 0.7755),
                              short 1-2 char prefix (0.600-0.700),
                              partial NIC / State+Year / Year+Type (0.550-0.650)
    Suggestions (0.350-0.449): Returned under suggestions[] ("Did you mean...")
    Suppressed (< 0.350)    : Excluded
"""

from __future__ import annotations

import math
from collections import Counter

from backend.app.classifier import normalize_cin_ocr
from backend.app.config import (
    CIN_REGEX,
    MATCHED_FIELD_RANK,
    RESULT_SCORE_THRESHOLD,
    SUGGESTION_SCORE_THRESHOLD,
)
from backend.app.models import ClassifiedQuery, CompanyRecord, ScoredCompany
from backend.app.normalization import normalize_basic, phonetic_skeleton

# Explicit, centralized convex weights for R_fuzzy (sum == 1.00)
FUZZY_WEIGHTS: dict[str, float] = {
    "idf_token": 0.32,
    "token_sort": 0.28,
    "jaro_winkler": 0.18,
    "trigram_cosine": 0.14,
    "phonetic": 0.08,
}

# Tier ceiling multipliers so fuzzy scores never cross into prefix/exact tiers
CURRENT_FUZZY_CEILING = 0.825
OLD_NAME_FUZZY_FACTOR = 0.94


# ---------------------------------------------------------------------------
# String similarity primitives (pure Python, zero external dependencies)
# ---------------------------------------------------------------------------


def damerau_levenshtein(a: str, b: str, max_distance: int | None = None) -> int:
    """Compute Optimal String Alignment (restricted Damerau-Levenshtein) distance."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if max_distance is not None and abs(la - lb) > max_distance:
        return max_distance + 1
    if la == 0:
        return lb
    if lb == 0:
        return la

    prev2: list[int] = [0] * (lb + 1)
    prev = list(range(lb + 1))

    for i in range(1, la + 1):
        curr = [i] + [0] * lb
        row_min = curr[0]
        ai = a[i - 1]
        for j in range(1, lb + 1):
            bj = b[j - 1]
            cost = 0 if ai == bj else 1
            val = min(
                prev[j] + 1,          # deletion
                curr[j - 1] + 1,      # insertion
                prev[j - 1] + cost,   # substitution
            )
            if i > 1 and j > 1 and ai == b[j - 2] and a[i - 2] == bj:
                val = min(val, prev2[j - 2] + 1)  # transposition
            curr[j] = val
            if val < row_min:
                row_min = val
        if max_distance is not None and row_min > max_distance:
            return max_distance + 1
        prev2 = prev
        prev = curr

    return prev[lb]


def jaro_winkler(s1: str, s2: str, prefix_weight: float = 0.1) -> float:
    """Compute Jaro-Winkler similarity in [0.0, 1.0]."""
    if s1 == s2:
        return 1.0 if s1 else 0.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0

    match_dist = max(len1, len2) // 2 - 1
    if match_dist < 0:
        match_dist = 0

    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0

    for i in range(len1):
        start = max(0, i - match_dist)
        end = min(i + match_dist + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = True
            s2_matches[j] = True
            matches += 1
            break

    if matches == 0:
        return 0.0

    transpositions = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            transpositions += 1
        k += 1

    jaro = (
        matches / len1
        + matches / len2
        + (matches - transpositions / 2.0) / matches
    ) / 3.0

    prefix = 0
    for i in range(min(4, len1, len2)):
        if s1[i] == s2[i]:
            prefix += 1
        else:
            break

    return jaro + prefix * prefix_weight * (1.0 - jaro)


def _padded_trigrams(text: str) -> Counter[str]:
    padded = f"  {text} "
    return Counter(padded[i : i + 3] for i in range(max(0, len(padded) - 2)))


def trigram_cosine(s1: str, s2: str) -> float:
    """Compute character 3-gram cosine similarity in [0.0, 1.0]."""
    if not s1 or not s2:
        return 0.0
    if s1 == s2:
        return 1.0
    c1 = _padded_trigrams(s1)
    c2 = _padded_trigrams(s2)
    dot = sum(v * c2[k] for k, v in c1.items() if k in c2)
    if dot == 0:
        return 0.0
    norm1 = math.sqrt(sum(v * v for v in c1.values()))
    norm2 = math.sqrt(sum(v * v for v in c2.values()))
    return dot / (norm1 * norm2)


def token_sort_similarity(s1: str, s2: str) -> float:
    """Compare alphabetically sorted tokens via Jaro-Winkler to handle word reordering."""
    if not s1 or not s2:
        return 0.0
    sorted1 = " ".join(sorted(s1.split()))
    sorted2 = " ".join(sorted(s2.split()))
    return jaro_winkler(sorted1, sorted2)


def idf_token_similarity(
    query_tokens: list[str],
    doc_tokens: list[str],
    idf_map: dict[str, float],
    default_idf: float,
) -> float:
    """Compute IDF-weighted best-token alignment similarity in [0.0, 1.0].

    Uses soft fuzzy matching between tokens so a 1-2 char typo in a high-IDF brand stem
    still receives partial credit rather than dropping to 0.
    """
    if not query_tokens or not doc_tokens:
        return 0.0

    q_unique = list(dict.fromkeys(query_tokens))
    d_unique = list(dict.fromkeys(doc_tokens))

    total_weight = 0.0
    matched_weight = 0.0
    for qt in q_unique:
        w = idf_map.get(qt, default_idf)
        total_weight += w
        if qt in d_unique:
            matched_weight += w
        else:
            best = max((jaro_winkler(qt, dt) for dt in d_unique), default=0.0)
            if best >= 0.72:
                matched_weight += w * best

    if total_weight == 0.0:
        return 0.0
    return min(1.0, matched_weight / total_weight)


def phonetic_token_similarity(query_phon_tokens: str, doc_phon_tokens: str) -> float:
    """Compute fraction of query phonetic skeletons matched in document phonetic tokens."""
    q_set = set(query_phon_tokens.split())
    d_set = set(doc_phon_tokens.split())
    if not q_set or not d_set:
        return 0.0
    overlap = len(q_set & d_set)
    if overlap == len(q_set):
        return 1.0
    # Fallback: check exact match against freshly computed skeleton for robustness
    return overlap / len(q_set)


def compute_highlight_spans(display_text: str, query_text: str) -> list[dict[str, object]]:
    """Return case-insensitive non-overlapping substring spans for client highlighting."""
    if not display_text or not query_text:
        return []
    text_lower = display_text.casefold()
    terms = [t.casefold() for t in query_text.split() if len(t) >= 2]
    if not terms:
        return []

    spans: list[tuple[int, int]] = []
    for term in dict.fromkeys(terms):
        start = text_lower.find(term)
        if start != -1:
            spans.append((start, start + len(term)))

    if not spans:
        return []
    spans.sort()
    merged: list[tuple[int, int]] = [spans[0]]
    for s, e in spans[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return [{"start": s, "end": e} for s, e in merged]


# ---------------------------------------------------------------------------
# Field-level scorers (Name, Old Name, CIN)
# ---------------------------------------------------------------------------


def _score_name_field(
    query: ClassifiedQuery,
    raw_value: str,
    norm_value: str,
    core_value: str,
    doc_entity_class: str,
    doc_phonetic: str,
    idf_map: dict[str, float],
    default_idf: float,
    is_old_name: bool,
) -> tuple[float, str, str, dict[str, float]] | None:
    """Score query against either current `name` or former `old_name`."""
    if not norm_value or not query.norm_name:
        return None

    field_label = "Former Name" if is_old_name else "Name"
    raw_query_cf = normalize_basic(query.executed_query).casefold()
    raw_value_cf = raw_value.casefold()

    # Tier 1 / Tier 3: Exact raw string match
    if raw_query_cf == raw_value_cf:
        score = 0.955 if is_old_name else 1.000
        mtype = "exact_old_name" if is_old_name else "exact_name"
        badge = "Former Name Match" if is_old_name else "Exact Name Match"
        return score, mtype, badge, {"exact_raw": score}

    # Tier 2 / Tier 3: Canonical normalized match (Pvt Ltd <-> Private Limited, M/s, etc.)
    if query.norm_name == norm_value:
        score = 0.945 if is_old_name else 0.990
        mtype = "canonical_old_name" if is_old_name else "canonical_name"
        badge = "Former Name Match" if is_old_name else "Exact Name Match"
        return score, mtype, badge, {"canonical_name": score}

    # Tier 4: Core brand+sector match (India/suffix stripped)
    if query.norm_core and query.norm_core == core_value:
        entity_mismatch = (
            query.entity_class != "NONE"
            and doc_entity_class != "NONE"
            and query.entity_class != doc_entity_class
        )
        if is_old_name:
            score = 0.895 if entity_mismatch else 0.900
            mtype = "core_old_name"
            badge = "Former Name Match"
        else:
            score = 0.910 if entity_mismatch else 0.930
            mtype = "core_name"
            badge = "Close Name Match" if entity_mismatch else "Core Name Match"
        return score, mtype, badge, {"core_name": score}

    # Short typeahead prefix (1-2 chars)
    if query.query_type == "short_prefix":
        if norm_value.startswith(query.norm_name):
            coverage = len(query.norm_name) / max(len(norm_value), 1)
            score = round(0.600 + 0.100 * coverage, 4)
            return score, "short_prefix", f"{field_label} Prefix", {"prefix_coverage": coverage}
        return None

    # Tier 5: Token-aligned prefix match (len >= 3)
    if len(query.norm_name) >= 3 and norm_value.startswith(query.norm_name):
        coverage = len(query.norm_name) / max(len(norm_value), 1)
        if is_old_name:
            score = round(0.835 + 0.020 * coverage, 4)
            mtype = "prefix_old_name"
            badge = "Former Name Prefix"
        else:
            score = round(0.860 + 0.030 * coverage, 4)
            mtype = "prefix_name"
            badge = "Prefix Match"
        return score, mtype, badge, {"prefix_coverage": round(coverage, 4)}

    # Tier 6: Multi-signal fuzzy similarity (convex combination R_fuzzy -> capped)
    q_tokens = query.norm_name.split()
    d_tokens = norm_value.split()

    sig_idf = idf_token_similarity(q_tokens, d_tokens, idf_map, default_idf)
    sig_sort = token_sort_similarity(query.norm_core or query.norm_name, core_value or norm_value)
    sig_jw = jaro_winkler(query.norm_name, norm_value)
    sig_tri = trigram_cosine(query.norm_name, norm_value)
    sig_phon = phonetic_token_similarity(query.phonetic_tokens, doc_phonetic)

    r_fuzzy = (
        FUZZY_WEIGHTS["idf_token"] * sig_idf
        + FUZZY_WEIGHTS["token_sort"] * sig_sort
        + FUZZY_WEIGHTS["jaro_winkler"] * sig_jw
        + FUZZY_WEIGHTS["trigram_cosine"] * sig_tri
        + FUZZY_WEIGHTS["phonetic"] * sig_phon
    )

    scaled = CURRENT_FUZZY_CEILING * r_fuzzy
    if is_old_name:
        scaled *= OLD_NAME_FUZZY_FACTOR
        mtype = "fuzzy_old_name"
        badge = "Similar Former Name"
    else:
        mtype = "fuzzy_name"
        badge = "Similar Name"

    score = round(scaled, 4)
    breakdown = {
        "idf_token": round(sig_idf, 4),
        "token_sort": round(sig_sort, 4),
        "jaro_winkler": round(sig_jw, 4),
        "trigram_cosine": round(sig_tri, 4),
        "phonetic": round(sig_phon, 4),
        "r_fuzzy": round(r_fuzzy, 4),
    }
    return score, mtype, badge, breakdown


def _score_cin_field(
    cin_query: str,
    record: CompanyRecord,
    is_short_prefix: bool,
) -> tuple[float, str, str, bool, dict[str, float]] | None:
    """Score query against a structurally valid 21-char CIN (DP6).

    Returns (score, match_type, match_badge, is_verified_identity, breakdown).
    CRITICAL (DP6): `is_verified_identity` is True ONLY for exact CIN matches.
    """
    if not cin_query or not CIN_REGEX.match(record.company_number):
        return None

    cin = record.norm_cin

    # Tier 1: Exact CIN match — the ONLY case marked verified identity
    if cin_query == cin:
        return 1.000, "exact_cin", "Exact CIN Match", True, {"exact_cin": 1.0}

    # Short 1-2 char prefix
    if is_short_prefix:
        if cin.startswith(cin_query):
            coverage = len(cin_query) / len(cin)
            score = round(0.600 + 0.100 * coverage, 4)
            return score, "cin_short_prefix", "Partial CIN Match", False, {"prefix_coverage": round(coverage, 4)}
        return None

    # Tier 3: Missing leading U/L exact 20-char body match (unverified!)
    if len(cin_query) == 20 and cin[1:] == cin_query:
        return 0.950, "cin_missing_prefix", "CIN Warning: Missing Prefix", False, {"missing_prefix": 0.95}

    # Tier 4: OCR-confusable-only match (unverified!)
    if len(cin_query) >= 19 and normalize_cin_ocr(cin_query) == normalize_cin_ocr(cin):
        return 0.925, "cin_ocr_match", "CIN Typo Match (OCR)", False, {"ocr_match": 0.925}

    # Tier 4/5: 1-2 edit Damerau-Levenshtein CIN typo (unverified!)
    if 18 <= len(cin_query) <= 23:
        dist = damerau_levenshtein(cin_query, cin, max_distance=2)
        if dist == 1:
            return 0.920, "cin_typo_1", "CIN Typo Match (1 char diff)", False, {"edit_distance": 1.0}
        if dist == 2:
            return 0.830, "cin_typo_2", "CIN Typo Match (2 char diff)", False, {"edit_distance": 2.0}

    # Tier 5: Exact CIN prefix (len >= 6)
    if len(cin_query) >= 6 and cin.startswith(cin_query):
        score = round(0.855 + 0.035 * (len(cin_query) / len(cin)), 4)
        return score, "cin_prefix", "Partial CIN Match", False, {"prefix_len": float(len(cin_query))}

    # Tier 5: Exact 6-digit registration suffix
    if len(cin_query) == 6 and cin_query.isdigit() and record.cin_reg_no == cin_query:
        return 0.850, "cin_reg_no", "Partial CIN Match (Reg No.)", False, {"reg_no_match": 1.0}

    # Tier 6: Partial 5-digit NIC code, State+Year, or Year+Type segments
    if len(cin_query) == 5 and cin_query.isdigit() and record.cin_nic == cin_query:
        return 0.620, "cin_nic", "Partial CIN Match (NIC Code)", False, {"nic_match": 1.0}
    if len(cin_query) == 6 and cin_query[:2].isalpha() and cin_query[2:].isdigit() and record.cin_state_year == cin_query:
        return 0.600, "cin_state_year", "Partial CIN Match (State/Year)", False, {"state_year_match": 1.0}
    if len(cin_query) == 7 and cin_query[:4].isdigit() and cin_query[4:].isalpha() and record.cin_year_type == cin_query:
        return 0.580, "cin_year_type", "Partial CIN Match (Year/Type)", False, {"year_type_match": 1.0}

    return None


# ---------------------------------------------------------------------------
# Public Stage 2 ranking entrypoint
# ---------------------------------------------------------------------------


def rank_candidates(
    query: ClassifiedQuery,
    candidates: list[CompanyRecord],
    idf_map: dict[str, float],
    default_idf: float,
    result_threshold: float = RESULT_SCORE_THRESHOLD,
    suggestion_threshold: float = SUGGESTION_SCORE_THRESHOLD,
) -> tuple[list[ScoredCompany], list[ScoredCompany]]:
    """Score, deduplicate, threshold (DP4), and deterministically sort candidates (DP2/DP3).

    Returns (results, suggestions), both sorted using the single canonical sort key:
        (-round(similarity_score, 4), matched_field_rank, state_normalized_asc, company_number_asc)
    """
    if not candidates or query.query_type in ("empty", "invalid_characters"):
        return [], []

    cin_query = query.extracted_cin_token or query.norm_cin
    is_short = query.query_type == "short_prefix"
    scored_best: dict[str, ScoredCompany] = {}

    for rec in candidates:
        field_options: list[ScoredCompany] = []

        # 1. Score CIN field (strictly valid CINs only — DP6)
        cin_score = _score_cin_field(cin_query, rec, is_short_prefix=is_short)
        if cin_score is not None:
            sc, mtype, badge, verified, breakdown = cin_score
            field_options.append(
                ScoredCompany(
                    record=rec,
                    similarity_score=sc,
                    matched_field="company_number",
                    match_type=mtype,
                    match_badge=badge,
                    former_name_note=None,
                    is_verified_identity=verified,
                    highlight_spans=compute_highlight_spans(rec.company_number, cin_query),
                    score_breakdown=breakdown,
                )
            )

        # 2. Score current `name`
        name_score = _score_name_field(
            query=query,
            raw_value=rec.name,
            norm_value=rec.norm_name,
            core_value=rec.norm_core_name,
            doc_entity_class=rec.name_entity_class,
            doc_phonetic=rec.phonetic_tokens_name,
            idf_map=idf_map,
            default_idf=default_idf,
            is_old_name=False,
        )
        if name_score is not None:
            sc, mtype, badge, breakdown = name_score
            field_options.append(
                ScoredCompany(
                    record=rec,
                    similarity_score=sc,
                    matched_field="name",
                    match_type=mtype,
                    match_badge=badge,
                    former_name_note=None,
                    is_verified_identity=False,
                    highlight_spans=compute_highlight_spans(rec.name, query.executed_query),
                    score_breakdown=breakdown,
                )
            )

        # 3. Score former `old_name`
        if rec.norm_old_name:
            old_score = _score_name_field(
                query=query,
                raw_value=rec.old_name,
                norm_value=rec.norm_old_name,
                core_value=rec.norm_core_old_name,
                doc_entity_class=rec.old_name_entity_class,
                doc_phonetic=rec.phonetic_tokens_old,
                idf_map=idf_map,
                default_idf=default_idf,
                is_old_name=True,
            )
            if old_score is not None:
                sc, mtype, badge, breakdown = old_score
                field_options.append(
                    ScoredCompany(
                        record=rec,
                        similarity_score=sc,
                        matched_field="old_name",
                        match_type=mtype,
                        match_badge=badge,
                        former_name_note=f"Formerly: {rec.old_name}",
                        is_verified_identity=False,
                        highlight_spans=compute_highlight_spans(rec.old_name, query.executed_query),
                        score_breakdown=breakdown,
                    )
                )

        if not field_options:
            continue

        # Pick best field for this company (higher score wins; ties broken by DP2 field rank)
        best = min(
            field_options,
            key=lambda item: (
                -round(item.similarity_score, 4),
                MATCHED_FIELD_RANK[item.matched_field],
            ),
        )
        scored_best[rec.company_number] = best

    all_scored = sorted(scored_best.values(), key=lambda item: item.sort_key)

    results = [item for item in all_scored if item.similarity_score >= result_threshold]
    suggestions = [
        item
        for item in all_scored
        if suggestion_threshold <= item.similarity_score < result_threshold
    ]
    return results, suggestions
