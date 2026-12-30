"""Domain dataclasses shared across retrieval, classification, and ranking layers."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CompanyRecord:
    """Immutable projection of a row from the versioned SQLite companies table."""

    id: int
    company_number: str
    name: str
    old_name: str
    state: str
    state_normalized: str
    incorporated: str
    incorporated_year: int
    status: str
    status_tone: str
    paid_up_capital_inr: int
    capital_display: str

    norm_cin: str
    norm_name: str
    norm_old_name: str
    norm_core_name: str
    norm_core_old_name: str
    name_entity_class: str
    old_name_entity_class: str
    phonetic_tokens_name: str
    phonetic_tokens_old: str

    cin_listing_flag: str
    cin_nic: str
    cin_roc: str
    cin_year: str
    cin_entity_type: str
    cin_reg_no: str
    cin_state_year: str
    cin_year_type: str


@dataclass(frozen=True, slots=True)
class ClassifiedQuery:
    """Normalized, truncated, and classified representation of a user query."""

    original_query: str
    executed_query: str
    norm_name: str
    norm_core: str
    entity_class: str
    norm_cin: str
    phonetic_tokens: str
    query_type: str  # 'empty' | 'invalid_characters' | 'short_prefix' | 'cin_full_or_near' | 'cin_partial_segment' | 'mixed_name_and_cin' | 'name_text'
    truncated: bool
    original_length: int
    extracted_cin_token: str = ""
    remaining_name_query: str = ""


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """Merged, deduplicated candidate records and per-channel hit telemetry."""

    candidates: list[CompanyRecord]
    channel_counts: dict[str, int] = field(default_factory=dict)
    caps_hit: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ScoredCompany:
    """Ranked company match with transparent scoring, badge, and verification metadata."""

    record: CompanyRecord
    similarity_score: float
    matched_field: str  # 'company_number' | 'name' | 'old_name'
    match_type: str
    match_badge: str
    former_name_note: str | None
    is_verified_identity: bool
    highlight_spans: list[dict[str, object]]
    score_breakdown: dict[str, float] = field(default_factory=dict)

    @property
    def sort_key(self) -> tuple[float, int, str, str]:
        """Single canonical deterministic sort key (DP2 + DP3 + total order)."""
        from backend.app.config import MATCHED_FIELD_RANK

        return (
            -round(self.similarity_score, 4),
            MATCHED_FIELD_RANK[self.matched_field],
            self.record.state_normalized.casefold(),
            self.record.company_number,
        )
