"""Manual read-only CLI tester for FileSure Company Search (zero DB mutations).

Usage (from repository root):
    python -m backend.scripts.manual_search_cli
    python -m backend.scripts.manual_search_cli --query "Everline Foods Pvt Ltd"
    python -m backend.scripts.manual_search_cli --query "Bluepeak" --status Active --state MH
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running directly (`python manual_search_cli.py`) from inside backend/scripts
_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from backend.app.classifier import classify_query
from backend.app.config import DEFAULT_ARTIFACTS_DIR
from backend.app.models import ScoredCompany
from backend.app.ranking import rank_candidates
from backend.app.repository import SQLiteSearchRepository


def _format_card(rank: int, item: ScoredCompany) -> str:
    rec = item.record
    lines = [
        f"#{rank}  [score={item.similarity_score:.4f}]  {item.match_badge}  "
        f"(matched_field={item.matched_field}, verified_identity={item.is_verified_identity})",
        f"    company_number     : {rec.company_number}",
        f"    name               : {rec.name}",
        f"    old_name           : {rec.old_name or '(none)'}",
        f"    state              : {rec.state} ({rec.state_normalized})",
        f"    incorporated       : {rec.incorporated}",
        f"    status             : {rec.status} [tone={rec.status_tone}]",
        f"    paid_up_capital_inr: {rec.paid_up_capital_inr:,} ({rec.capital_display})",
    ]
    if item.former_name_note:
        lines.append(f"    former_name_note   : {item.former_name_note}")
    if item.score_breakdown:
        parts = ", ".join(f"{k}={v}" for k, v in item.score_breakdown.items())
        lines.append(f"    score_breakdown    : {parts}")
    return "\n".join(lines)


def _run_query(
    repo: SQLiteSearchRepository,
    raw_query: str,
    statuses: list[str] | None = None,
    states: list[str] | None = None,
    top_k: int = 5,
) -> None:
    classified = classify_query(raw_query)
    print("\n" + "=" * 78)
    print(f"original_query : {classified.original_query!r}")
    print(f"executed_query : {classified.executed_query!r}  (truncated={classified.truncated})")
    print(f"query_type     : {classified.query_type}")

    if classified.query_type in ("empty", "invalid_characters"):
        print("No searchable terms provided. Please enter a company name or CIN.")
        print("=" * 78)
        return

    retrieved = repo.retrieve_candidates(classified, statuses=statuses, states=states)
    results, suggestions = rank_candidates(
        query=classified,
        candidates=retrieved.candidates,
        idf_map=repo.idf_map,
        default_idf=repo.default_idf,
    )

    channels = ", ".join(f"{k}={v}" for k, v in retrieved.channel_counts.items())
    print(f"channels       : {channels or '(none)'} | total_candidates={len(retrieved.candidates)}")
    print(f"results_found  : {len(results)} | suggestions_found={len(suggestions)}")
    print("-" * 78)

    if results:
        print(f"TOP {min(top_k, len(results))} RESULTS:")
        for idx, item in enumerate(results[:top_k], start=1):
            print(_format_card(idx, item))
            if idx < min(top_k, len(results)):
                print()
    elif suggestions:
        print("NO PRIMARY RESULTS — DID YOU MEAN (TOP SUGGESTIONS):")
        for idx, item in enumerate(suggestions[:top_k], start=1):
            print(_format_card(idx, item))
            if idx < min(top_k, len(suggestions)):
                print()
    else:
        print("No matching companies found.")

    print("=" * 78)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read-only manual CLI tester for FileSure Company Search."
    )
    parser.add_argument(
        "--query",
        "-q",
        type=str,
        default=None,
        help="Run a single query non-interactively and exit.",
    )
    parser.add_argument(
        "--status",
        action="append",
        default=None,
        help="Filter by status (repeatable, e.g. --status Active --status Amalgamated).",
    )
    parser.add_argument(
        "--state",
        action="append",
        default=None,
        help="Filter by state name or RoC code (repeatable, e.g. --state MH --state Karnataka).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=5,
        help="Number of top results to display (default: 5).",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=DEFAULT_ARTIFACTS_DIR,
        help="Directory containing manifest.json and versioned .db artifact.",
    )
    args = parser.parse_args()

    # Strictly read-only immutable connection (mode=ro&immutable=1)
    repo = SQLiteSearchRepository.from_artifacts_dir(args.artifacts)
    info = repo.health_check()
    print(
        f"Loaded READ-ONLY DB: {info['db_filename']} "
        f"(rows={info['row_count']}, sqlite={info['sqlite_version']})"
    )

    try:
        if args.query is not None:
            _run_query(repo, args.query, statuses=args.status, states=args.state, top_k=args.top)
            return

        print("Enter a company name or CIN (type 'exit' or 'quit' to stop):")
        while True:
            try:
                user_input = input("\nsearch> ")
            except (EOFError, KeyboardInterrupt):
                print("\nExiting.")
                break
            if user_input.strip().lower() in ("exit", "quit"):
                print("Exiting.")
                break
            _run_query(repo, user_input, statuses=args.status, states=args.state, top_k=args.top)
    finally:
        repo.close()


if __name__ == "__main__":
    main()
