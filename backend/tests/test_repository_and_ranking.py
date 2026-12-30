"""Step 2 tests for 6-channel SQLite retrieval, multi-signal ranking, and DP2/DP3/DP6/DP7 rules."""

from __future__ import annotations

import math

import pytest

from backend.app.classifier import classify_query
from backend.app.config import DEFAULT_ARTIFACTS_DIR
from backend.app.ranking import (
    CURRENT_FUZZY_CEILING,
    FUZZY_WEIGHTS,
    OLD_NAME_FUZZY_FACTOR,
    damerau_levenshtein,
    rank_candidates,
)
from backend.app.repository import SQLiteSearchRepository


@pytest.fixture(scope="module")
def repo() -> SQLiteSearchRepository:
    repository = SQLiteSearchRepository.from_artifacts_dir(DEFAULT_ARTIFACTS_DIR)
    yield repository
    repository.close()


def _search(
    repo: SQLiteSearchRepository,
    raw_query: str,
    statuses: list[str] | None = None,
    states: list[str] | None = None,
):
    q = classify_query(raw_query)
    retrieved = repo.retrieve_candidates(q, statuses=statuses, states=states)
    results, suggestions = rank_candidates(
        query=q,
        candidates=retrieved.candidates,
        idf_map=repo.idf_map,
        default_idf=repo.default_idf,
    )
    return q, retrieved, results, suggestions


def test_fuzzy_weights_are_convex_and_sum_to_one() -> None:
    assert math.isclose(sum(FUZZY_WEIGHTS.values()), 1.0, rel_tol=1e-9, abs_tol=1e-9)
    assert CURRENT_FUZZY_CEILING < 0.830  # strictly below Tier 5 floor
    assert OLD_NAME_FUZZY_FACTOR < 1.0


def test_exact_name_and_duplicate_alphabetical_state_order_dp3(repo: SQLiteSearchRepository) -> None:
    _, retrieved, results, _ = _search(repo, "Kaveriya Trading Private Limited")
    assert retrieved.channel_counts["exact_name"] >= 2

    exact_hits = [r for r in results if r.similarity_score == 1.0 and r.matched_field == "name"]
    assert len(exact_hits) >= 2
    states = [r.record.state_normalized for r in exact_hits]
    assert states == sorted(states)


def test_name_outranks_old_name_collision_dp2(repo: SQLiteSearchRepository) -> None:
    _, _, results, _ = _search(repo, "Harbourly Electricals Private Limited")
    assert len(results) >= 2

    current_hits = [r for r in results if r.matched_field == "name" and r.similarity_score >= 0.99]
    old_hits = [r for r in results if r.matched_field == "old_name" and r.similarity_score >= 0.94]
    assert old_hits, "Expected at least one former-name match for Harbourly Electricals Private Limited"
    assert old_hits[0].former_name_note is not None
    assert "Formerly:" in old_hits[0].former_name_note

    if current_hits:
        first_old_idx = next(i for i, r in enumerate(results) if r.matched_field == "old_name")
        last_exact_current_idx = max(
            i for i, r in enumerate(results) if r.matched_field == "name" and r.similarity_score >= 0.99
        )
        assert last_exact_current_idx < first_old_idx


def test_old_name_canonical_suffix_match(repo: SQLiteSearchRepository) -> None:
    _, _, results, _ = _search(repo, "Everline Foods Pvt Ltd")
    matched = [r for r in results if r.record.company_number == "U91543WB1991PTC100411"]
    assert matched
    assert matched[0].matched_field == "old_name"
    assert matched[0].similarity_score == 0.955
    assert matched[0].match_badge == "Former Name Match"

    _, _, results_canon, _ = _search(repo, "Everline Foods Private Limited")
    matched_canon = [r for r in results_canon if r.record.company_number == "U91543WB1991PTC100411"]
    assert matched_canon
    assert matched_canon[0].matched_field == "old_name"
    assert matched_canon[0].similarity_score == 0.945


def test_misspelled_and_phonetic_name_ranking_math(repo: SQLiteSearchRepository) -> None:
    _, _, results, _ = _search(repo, "Kaveria Tradng")
    assert results
    top = results[0]
    assert "kaveriya" in top.record.norm_name
    assert top.similarity_score <= CURRENT_FUZZY_CEILING

    # Verify reported score matches the explicit weighted formula
    bd = top.score_breakdown
    expected_r = (
        FUZZY_WEIGHTS["idf_token"] * bd["idf_token"]
        + FUZZY_WEIGHTS["token_sort"] * bd["token_sort"]
        + FUZZY_WEIGHTS["jaro_winkler"] * bd["jaro_winkler"]
        + FUZZY_WEIGHTS["trigram_cosine"] * bd["trigram_cosine"]
        + FUZZY_WEIGHTS["phonetic"] * bd["phonetic"]
    )
    assert math.isclose(bd["r_fuzzy"], expected_r, abs_tol=0.002)


def test_exact_cin_vs_typo_cin_verification_policy_dp6(repo: SQLiteSearchRepository) -> None:
    # Exact CIN -> verified identity True
    _, _, exact_results, _ = _search(repo, "U63241UP2023PTC100000")
    assert exact_results
    assert exact_results[0].record.company_number == "U63241UP2023PTC100000"
    assert exact_results[0].similarity_score == 1.0
    assert exact_results[0].is_verified_identity is True

    # 1-char typo CIN -> matched with warning badge and NEVER verified identity
    q_typo, _, typo_results, _ = _search(repo, "U63241UP2023PTC100009")
    assert q_typo.original_query == "U63241UP2023PTC100009"
    hit = [r for r in typo_results if r.record.company_number == "U63241UP2023PTC100000"]
    assert hit
    assert hit[0].is_verified_identity is False
    assert hit[0].similarity_score == 0.920
    assert "Typo" in hit[0].match_badge
    assert damerau_levenshtein("U63241UP2023PTC100009", "U63241UP2023PTC100000") == 1

    # Partial 6-digit registration suffix -> unverified
    _, _, reg_results, _ = _search(repo, "100000")
    assert reg_results
    assert reg_results[0].record.company_number == "U63241UP2023PTC100000"
    assert reg_results[0].is_verified_identity is False
    assert reg_results[0].similarity_score == 0.850


def test_status_and_state_filters_dp7(repo: SQLiteSearchRepository) -> None:
    _, _, results, _ = _search(repo, "Bluepeak", statuses=["Active"], states=["MH"])
    assert results
    for item in results:
        assert item.record.status == "Active"
        assert item.record.state_normalized == "Maharashtra"


def test_fts5_and_sql_injection_inputs_are_safe(repo: SQLiteSearchRepository) -> None:
    for payload in ["' OR 1=1 --", 'Bluepeak NEAR * "test"', "NOT (Active)"]:
        _, _, results, suggestions = _search(repo, payload)
        assert isinstance(results, list)
        assert isinstance(suggestions, list)


def test_canonical_sorting_is_repeatable(repo: SQLiteSearchRepository) -> None:
    _, _, r1, s1 = _search(repo, "Manthan Logistics")
    _, _, r2, s2 = _search(repo, "Manthan Logistics")
    assert [x.record.company_number for x in r1] == [x.record.company_number for x in r2]
    assert [x.record.company_number for x in s1] == [x.record.company_number for x in s2]
