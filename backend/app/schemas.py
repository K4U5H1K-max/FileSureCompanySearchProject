"""Pydantic v2 response schemas for FileSure Company Search API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

QueryState = Literal[
    "ok",
    "truncated",
    "empty",
    "invalid_characters",
    "no_results",
    "low_confidence_suggestions",
]


class HighlightSpan(BaseModel):
    start: int = Field(..., ge=0)
    end: int = Field(..., ge=0)


class FiltersApplied(BaseModel):
    status: list[str] = Field(default_factory=list)
    state: list[str] = Field(default_factory=list)


class UIGuidance(BaseModel):
    title: str
    message: str
    hints: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class CompanyResultItem(BaseModel):
    company_number: str
    name: str
    old_name: str | None = None
    state: str
    status: str
    status_tone: str
    incorporated: str
    incorporated_year: int
    paid_up_capital_inr: int
    capital_display: str

    similarity_score: float = Field(..., ge=0.0, le=1.0)
    matched_field: Literal["company_number", "name", "old_name"]
    match_type: str
    match_badge: str
    former_name_note: str | None = None
    is_verified_identity: bool
    highlight_spans: list[HighlightSpan] = Field(default_factory=list)
    score_breakdown: dict[str, float] = Field(default_factory=dict)


class SearchMeta(BaseModel):
    latency_ms: float
    total_results: int
    total_suggestions: int
    limit: int
    db_version: str
    channel_counts: dict[str, int] = Field(default_factory=dict)
    caps_hit: dict[str, bool] = Field(default_factory=dict)


class SearchResponse(BaseModel):
    original_query: str
    executed_query: str
    query_type: str
    query_state: QueryState
    truncated: bool
    original_length: int
    max_length: int
    filters_applied: FiltersApplied
    ui_guidance: UIGuidance | None = None
    results: list[CompanyResultItem] = Field(default_factory=list)
    suggestions: list[CompanyResultItem] = Field(default_factory=list)
    meta: SearchMeta


class FiltersResponse(BaseModel):
    statuses: list[str]
    states: list[str]


class HealthResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str
    db_filename: str
    version: str
    row_count: int
    sqlite_version: str
    trigram_tokenizer: bool
