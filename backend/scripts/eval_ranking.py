"""Offline ranking quality and latency evaluation suite for FileSure Company Search.

Usage:
    python -m backend.scripts.eval_ranking
    # or from inside backend/scripts:
    python eval_ranking.py
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

# Allow running directly (`python eval_ranking.py`) from inside backend/scripts
_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from backend.app.classifier import classify_query
from backend.app.config import DEFAULT_ARTIFACTS_DIR
from backend.app.ranking import rank_candidates
from backend.app.repository import SQLiteSearchRepository


@dataclass(frozen=True)
class EvalCase:
    label: str
    query: str
    expected_cin: str | None = None
    expected_name_contains: str | None = None
    expected_matched_field: str | None = None
    expect_verified_identity: bool | None = None
    expect_empty_results: bool = False


GOLDEN_CASES: tuple[EvalCase, ...] = (
    # Exact / canonical current name
    EvalCase(
        label="exact_current_name",
        query="Bluepeak Infra India Limited",
        expected_cin="U26441RJ1988PLC100137",
        expected_matched_field="name",
        expect_verified_identity=False,
    ),
    EvalCase(
        label="canonical_suffix_and_ms",
        query="M/s. Chandika Textiles Pvt. Ltd.",
        expected_name_contains="chandika textiles",
        expected_matched_field="name",
    ),
    # Old name lookups
    EvalCase(
        label="exact_old_name_pvt_ltd",
        query="Everline Foods Pvt Ltd",
        expected_cin="U91543WB1991PTC100411",
        expected_matched_field="old_name",
    ),
    EvalCase(
        label="canonical_old_name_private_limited",
        query="Everline Foods Private Limited",
        expected_cin="U91543WB1991PTC100411",
        expected_matched_field="old_name",
    ),
    EvalCase(
        label="old_name_collision_harbourly",
        query="Harbourly Electricals Private Limited",
        expected_name_contains="harbourly electricals",
    ),
    # Misspelled / phonetic / reordered names
    EvalCase(
        label="phonetic_typo_kaveria",
        query="Kaveria Tradng",
        expected_name_contains="kaveriya",
    ),
    EvalCase(
        label="typo_blupiek",
        query="Blupiek Infra",
        expected_name_contains="bluepeak",
    ),
    EvalCase(
        label="reordered_tokens",
        query="Logistics Manthan",
        expected_name_contains="manthan logistics",
    ),
    EvalCase(
        label="phonetic_vasundhara",
        query="Vasundhara Software",
        expected_name_contains="vasundhra",
    ),
    # CIN exact / typo / OCR / partial
    EvalCase(
        label="exact_cin_verified",
        query="U63241UP2023PTC100000",
        expected_cin="U63241UP2023PTC100000",
        expected_matched_field="company_number",
        expect_verified_identity=True,
    ),
    EvalCase(
        label="missing_prefix_cin_unverified",
        query="63241UP2023PTC100000",
        expected_cin="U63241UP2023PTC100000",
        expected_matched_field="company_number",
        expect_verified_identity=False,
    ),
    EvalCase(
        label="cin_1_edit_typo_unverified",
        query="U63241UP2023PTC100009",
        expected_cin="U63241UP2023PTC100000",
        expected_matched_field="company_number",
        expect_verified_identity=False,
    ),
    EvalCase(
        label="cin_ocr_confusable_unverified",
        query="U63241UP2O23PTC100000",
        expected_cin="U63241UP2023PTC100000",
        expected_matched_field="company_number",
        expect_verified_identity=False,
    ),
    EvalCase(
        label="cin_reg_no_6_digit",
        query="100000",
        expected_cin="U63241UP2023PTC100000",
        expected_matched_field="company_number",
        expect_verified_identity=False,
    ),
    # Edge cases (empty / invalid / gibberish)
    EvalCase(label="empty_input", query="   ", expect_empty_results=True),
    EvalCase(label="symbols_only", query="!@#$%^&*", expect_empty_results=True),
    EvalCase(label="gibberish_no_results", query="zxqwertyplmkjhgf", expect_empty_results=True),
)


def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, max(0, int(round((p / 100.0) * (len(sorted_values) - 1)))))
    return round(sorted_values[idx], 2)


def run_evaluation(artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR) -> dict[str, object]:
    repo = SQLiteSearchRepository.from_artifacts_dir(artifacts_dir)
    try:
        latencies_ms: list[float] = []
        reciprocal_ranks: list[float] = []
        hit1 = 0
        hit5 = 0
        rankable_count = 0
        case_reports: list[dict[str, object]] = []

        for case in GOLDEN_CASES:
            t0 = time.perf_counter()
            q = classify_query(case.query)
            retrieved = repo.retrieve_candidates(q)
            results, _ = rank_candidates(q, retrieved.candidates, repo.idf_map, repo.default_idf)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            if case.expect_empty_results:
                passed = len(results) == 0
                case_reports.append({"label": case.label, "passed": passed, "latency_ms": round(elapsed_ms, 2)})
                continue

            rankable_count += 1
            matched_rank: int | None = None
            for idx, item in enumerate(results, start=1):
                cin_ok = case.expected_cin is None or item.record.company_number == case.expected_cin
                name_ok = (
                    case.expected_name_contains is None
                    or case.expected_name_contains.lower() in item.record.name.lower()
                    or case.expected_name_contains.lower() in item.record.old_name.lower()
                )
                field_ok = (
                    case.expected_matched_field is None
                    or item.matched_field == case.expected_matched_field
                )
                ver_ok = (
                    case.expect_verified_identity is None
                    or item.is_verified_identity is case.expect_verified_identity
                )
                if cin_ok and name_ok and field_ok and ver_ok:
                    matched_rank = idx
                    break

            passed = matched_rank is not None and matched_rank <= 5
            if matched_rank == 1:
                hit1 += 1
            if matched_rank is not None and matched_rank <= 5:
                hit5 += 1
            reciprocal_ranks.append(1.0 / matched_rank if matched_rank else 0.0)

            case_reports.append(
                {
                    "label": case.label,
                    "passed": passed,
                    "rank": matched_rank,
                    "top_score": results[0].similarity_score if results else None,
                    "latency_ms": round(elapsed_ms, 2),
                }
            )

        latencies_ms.sort()
        total_passed = sum(1 for r in case_reports if r["passed"])
        return {
            "total_cases": len(GOLDEN_CASES),
            "passed_cases": total_passed,
            "pass_rate": round(total_passed / len(GOLDEN_CASES), 4),
            "hit_at_1": round(hit1 / max(rankable_count, 1), 4),
            "hit_at_5": round(hit5 / max(rankable_count, 1), 4),
            "mrr": round(sum(reciprocal_ranks) / max(rankable_count, 1), 4),
            "latency_p50_ms": _percentile(latencies_ms, 50),
            "latency_p95_ms": _percentile(latencies_ms, 95),
            "latency_p99_ms": _percentile(latencies_ms, 99),
            "cases": case_reports,
        }
    finally:
        repo.close()


def main() -> None:
    report = run_evaluation()
    print(json.dumps(report, indent=2))
    if report["passed_cases"] != report["total_cases"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
