"""Application service orchestrating validation, 6-channel retrieval, ranking, and UX guidance."""

from __future__ import annotations

import time

from backend.app.classifier import classify_query
from backend.app.config import MAX_QUERY_LENGTH, VALID_STATUSES
from backend.app.models import ScoredCompany
from backend.app.normalization import canonical_state_name
from backend.app.ranking import rank_candidates
from backend.app.repository import CompanySearchRepository
from backend.app.schemas import (
    CompanyResultItem,
    FiltersApplied,
    HighlightSpan,
    SearchMeta,
    SearchResponse,
    UIGuidance,
)

CURATED_EXAMPLES: list[str] = [
    "Bluepeak Infra India Limited",
    "Everline Foods Pvt Ltd",
    "Kaveriya Trading",
    "U63241UP2023PTC100000",
]


def _to_result_item(item: ScoredCompany, include_breakdown: bool = False) -> CompanyResultItem:
    rec = item.record
    return CompanyResultItem(
        company_number=rec.company_number,
        name=rec.name,
        old_name=rec.old_name or None,
        state=rec.state,
        status=rec.status,
        status_tone=rec.status_tone,
        incorporated=rec.incorporated,
        incorporated_year=rec.incorporated_year,
        paid_up_capital_inr=rec.paid_up_capital_inr,
        capital_display=rec.capital_display,
        similarity_score=item.similarity_score,
        matched_field=item.matched_field,  # type: ignore[arg-type]
        match_type=item.match_type,
        match_badge=item.match_badge,
        former_name_note=item.former_name_note,
        is_verified_identity=item.is_verified_identity,
        highlight_spans=[HighlightSpan(start=s["start"], end=s["end"]) for s in item.highlight_spans],  # type: ignore[arg-type]
        score_breakdown=item.score_breakdown if include_breakdown else {},
    )


def _normalize_filter_values(raw_values: list[str] | None) -> list[str]:
    if not raw_values:
        return []
    items: list[str] = []
    for val in raw_values:
        for part in val.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in items:
                items.append(cleaned)
    return items


class CompanySearchService:
    """Stateless orchestration service sitting between FastAPI and CompanySearchRepository."""

    def __init__(self, repository: CompanySearchRepository) -> None:
        self._repo = repository

    def search(
        self,
        q: str | None = None,
        statuses: list[str] | None = None,
        states: list[str] | None = None,
        limit: int = 20,
        include_breakdown: bool = False,
    ) -> SearchResponse:
        started = time.perf_counter()

        clean_statuses = _normalize_filter_values(statuses)
        invalid_statuses = [s for s in clean_statuses if s not in VALID_STATUSES]
        if invalid_statuses:
            raise ValueError(
                f"Invalid status filter(s): {', '.join(invalid_statuses)}. "
                f"Allowed values: {', '.join(VALID_STATUSES)}."
            )

        raw_states = _normalize_filter_values(states)
        clean_states = [canonical_state_name(s) for s in raw_states]
        filters_applied = FiltersApplied(status=clean_statuses, state=clean_states)

        classified = classify_query(q)
        db_version = str(self._repo.manifest.get("version", "unknown"))

        # Empty input -> 200 OK with zero-instruction examples
        if classified.query_type == "empty":
            return SearchResponse(
                original_query=classified.original_query,
                executed_query="",
                query_type=classified.query_type,
                query_state="empty",
                truncated=False,
                original_length=classified.original_length,
                max_length=MAX_QUERY_LENGTH,
                filters_applied=filters_applied,
                ui_guidance=UIGuidance(
                    title="Search Indian companies",
                    message="Enter a current name, former name, approximate spelling, or 21-character CIN.",
                    hints=[
                        "Search works even if a company changed its name or has a minor spelling mistake.",
                        "Use status and state filters to narrow duplicate company names.",
                    ],
                    examples=CURATED_EXAMPLES,
                ),
                results=[],
                suggestions=[],
                meta=SearchMeta(
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    total_results=0,
                    total_suggestions=0,
                    limit=limit,
                    db_version=db_version,
                ),
            )

        # Symbols/punctuation only -> 200 OK with helpful guidance
        if classified.query_type == "invalid_characters":
            return SearchResponse(
                original_query=classified.original_query,
                executed_query=classified.executed_query,
                query_type=classified.query_type,
                query_state="invalid_characters",
                truncated=classified.truncated,
                original_length=classified.original_length,
                max_length=MAX_QUERY_LENGTH,
                filters_applied=filters_applied,
                ui_guidance=UIGuidance(
                    title="No letters or numbers found",
                    message="Please enter a company name or 21-character CIN using letters or digits.",
                    hints=["Remove extra symbols or punctuation and try again."],
                    examples=CURATED_EXAMPLES,
                ),
                results=[],
                suggestions=[],
                meta=SearchMeta(
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    total_results=0,
                    total_suggestions=0,
                    limit=limit,
                    db_version=db_version,
                ),
            )

        retrieved = self._repo.retrieve_candidates(
            query=classified,
            statuses=clean_statuses or None,
            states=clean_states or None,
        )
        all_results, all_suggestions = rank_candidates(
            query=classified,
            candidates=retrieved.candidates,
            idf_map=self._repo.idf_map,
            default_idf=self._repo.default_idf,
        )

        page_results = all_results[:limit]
        page_suggestions = all_suggestions[:3] if not page_results else []

        # Determine query_state and client guidance banner
        guidance: UIGuidance | None = None
        if classified.truncated:
            query_state = "truncated"
            guidance = UIGuidance(
                title="Search query was shortened",
                message=(
                    f"Showing matches for the first {len(classified.executed_query)} characters "
                    f"(limit: {MAX_QUERY_LENGTH})."
                ),
                hints=[
                    "Remove addresses, dates, or email signatures for more accurate results.",
                ],
            )
        elif page_results:
            query_state = "ok"
            if classified.query_type == "short_prefix":
                guidance = UIGuidance(
                    title="Showing prefix matches",
                    message="Type at least 3 characters for typo-tolerant and former-name search.",
                )
        elif page_suggestions:
            query_state = "low_confidence_suggestions"
            guidance = UIGuidance(
                title="No exact matches — did you mean?",
                message="We couldn't find a strong match, but these companies look somewhat similar.",
                hints=[
                    "Double-check the spelling of the brand name or try the 21-character CIN.",
                    "If you applied status or state filters, try clearing them.",
                ],
            )
        else:
            query_state = "no_results"
            hints = [
                "Check the spelling or try fewer words (for example, just the brand name).",
                "You can also search by a former company name or 21-character CIN.",
            ]
            if clean_statuses or clean_states:
                hints.append("Try removing your status or state filters to see all records.")
            guidance = UIGuidance(
                title="No matching companies found",
                message=f"No companies matched '{classified.executed_query}'.",
                hints=hints,
                examples=CURATED_EXAMPLES,
            )

        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return SearchResponse(
            original_query=classified.original_query,
            executed_query=classified.executed_query,
            query_type=classified.query_type,
            query_state=query_state,  # type: ignore[arg-type]
            truncated=classified.truncated,
            original_length=classified.original_length,
            max_length=MAX_QUERY_LENGTH,
            filters_applied=filters_applied,
            ui_guidance=guidance,
            results=[_to_result_item(r, include_breakdown=include_breakdown) for r in page_results],
            suggestions=[
                _to_result_item(s, include_breakdown=include_breakdown) for s in page_suggestions
            ],
            meta=SearchMeta(
                latency_ms=latency_ms,
                total_results=len(all_results),
                total_suggestions=len(all_suggestions),
                limit=limit,
                db_version=db_version,
                channel_counts=retrieved.channel_counts,
                caps_hit=retrieved.caps_hit,
            ),
        )
