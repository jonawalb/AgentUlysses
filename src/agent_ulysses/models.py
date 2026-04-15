"""Data models for Agent Ulysses.

All opportunity, validation, and report data structures are defined here
using Pydantic for strict validation and serialization.
"""

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, HttpUrl


class OpportunityType(str, Enum):
    """Funding vehicle classification."""

    GRANT = "grant"
    COOPERATIVE_AGREEMENT = "cooperative_agreement"
    CONTRACT = "contract"
    BAA = "broad_agency_announcement"
    RFP = "request_for_proposals"
    RFI = "request_for_information"
    FELLOWSHIP = "fellowship"
    PRIZE_CHALLENGE = "prize_challenge"
    SBIR_STTR = "sbir_sttr"
    OTHER = "other"
    UNKNOWN = "unknown"


class OpportunityStatus(str, Enum):
    """Current status of the opportunity."""

    OPEN = "open"
    FORECASTED = "forecasted"
    CLOSED = "closed"
    ARCHIVED = "archived"
    ROLLING = "rolling"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"


class PriorityFlag(str, Enum):
    """Priority classification for report."""

    HIGH_PRIORITY = "High Priority"
    STRONG_FIT = "Strong Fit"
    WORTH_MONITORING = "Worth Monitoring"
    NEEDS_HUMAN_REVIEW = "Needs Human Review"
    AMBIGUOUS_DEADLINE = "Ambiguous Deadline"
    ROLLING_OPPORTUNITY = "Rolling Opportunity"
    REQUIRES_ELIGIBILITY_CHECK = "Requires Institutional Eligibility Check"


class ExclusionReason(str, Enum):
    """Why an opportunity was excluded from the report."""

    EXPIRED = "deadline_expired"
    CLOSED = "status_closed"
    ARCHIVED = "notice_archived"
    IRRELEVANT = "below_relevance_threshold"
    DUPLICATE = "duplicate_entry"
    DEAD_LINK = "url_not_accessible"
    PARSE_FAILURE = "could_not_parse"
    NO_DEADLINE = "no_deadline_found"
    INELIGIBLE = "not_eligible_for_universities"
    AMBIGUOUS_STATUS = "ambiguous_status_excluded"


class ValidationResult(BaseModel):
    """Result of validating a single opportunity."""

    is_valid: bool
    url_accessible: bool = False
    url_status_code: Optional[int] = None
    deadline_verified: bool = False
    deadline_is_future: bool = False
    deadline_is_ambiguous: bool = False
    status_verified: bool = False
    exclusion_reason: Optional[ExclusionReason] = None
    validation_notes: list[str] = Field(default_factory=list)
    validated_at: datetime = Field(default_factory=datetime.utcnow)


class SourceHealth(BaseModel):
    """Health status of a source adapter after a run."""

    source_name: str
    display_name: str
    enabled: bool
    accessible: bool
    error_message: Optional[str] = None
    opportunities_found: int = 0
    opportunities_after_filter: int = 0
    response_time_seconds: Optional[float] = None
    checked_at: datetime = Field(default_factory=datetime.utcnow)


class Opportunity(BaseModel):
    """A single funding opportunity with all required fields.

    Every field that cannot be extracted is explicitly None, never silently defaulted.
    """

    # --- Identity ---
    id: str = Field(description="Internal unique ID (source_name:external_id)")
    title: str
    description: Optional[str] = None

    # --- Sponsor ---
    sponsor: str = Field(description="Funding agency or organization")
    sponsor_agency_code: Optional[str] = None
    sub_agency: Optional[str] = None

    # --- Dates ---
    posted_date: Optional[date] = None
    deadline: Optional[date] = None
    deadline_text: Optional[str] = Field(
        default=None,
        description="Raw deadline text from source when date parsing is ambiguous",
    )
    close_date: Optional[date] = None

    # --- Status ---
    status: OpportunityStatus = OpportunityStatus.UNKNOWN
    opportunity_type: OpportunityType = OpportunityType.UNKNOWN

    # --- Financial ---
    award_ceiling: Optional[float] = None
    award_floor: Optional[float] = None
    estimated_total_funding: Optional[float] = None
    indirect_cost_notes: Optional[str] = None

    # --- Eligibility ---
    eligible_applicants: Optional[str] = None
    eligibility_notes: Optional[str] = None

    # --- Source ---
    source_name: str = Field(description="Adapter name that found this opportunity")
    source_display_name: Optional[str] = None
    source_url: Optional[str] = Field(
        default=None, description="Live URL to the opportunity page"
    )
    application_url: Optional[str] = None

    # --- Relevance (populated by scorer) ---
    relevance_score: float = Field(
        default=0.0, ge=0.0, le=1.0, description="0.0 to 1.0 relevance score"
    )
    relevance_rationale: Optional[str] = None
    matched_profiles: list[str] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    suggested_mason_fit: Optional[str] = None
    priority_flags: list[PriorityFlag] = Field(default_factory=list)
    recommended_next_step: Optional[str] = None

    # --- Scoring (populated by scorer) ---
    confidence_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Confidence in data accuracy and completeness",
    )
    composite_score: float = Field(
        default=0.0, ge=0.0, le=1.0, description="Weighted composite ranking score"
    )

    # --- Validation (populated by validator) ---
    validation: Optional[ValidationResult] = None

    # --- Metadata ---
    date_accessed: datetime = Field(default_factory=datetime.utcnow)
    keywords_from_source: list[str] = Field(default_factory=list)
    cfda_numbers: list[str] = Field(default_factory=list)
    funding_opportunity_number: Optional[str] = None
    raw_data: Optional[dict] = Field(
        default=None, description="Original source data for debugging"
    )


class ExcludedOpportunity(BaseModel):
    """An opportunity that was found but excluded from the report."""

    title: str
    sponsor: Optional[str] = None
    source_name: str
    source_url: Optional[str] = None
    exclusion_reason: ExclusionReason
    exclusion_detail: Optional[str] = None
    date_accessed: datetime = Field(default_factory=datetime.utcnow)


class RunMetadata(BaseModel):
    """Metadata about a single Agent Ulysses run."""

    run_id: str
    run_start: datetime
    run_end: Optional[datetime] = None
    deadline_cutoff: date
    sources_checked: int = 0
    sources_accessible: int = 0
    sources_failed: int = 0
    total_opportunities_found: int = 0
    total_after_dedup: int = 0
    total_validated: int = 0
    total_included: int = 0
    total_excluded: int = 0
    dry_run: bool = False
    config_snapshot: Optional[dict] = None
    query_keywords_used: list[str] = Field(default_factory=list)


class ReportData(BaseModel):
    """Complete data package for report generation."""

    metadata: RunMetadata
    opportunities: list[Opportunity] = Field(default_factory=list)
    excluded: list[ExcludedOpportunity] = Field(default_factory=list)
    source_health: list[SourceHealth] = Field(default_factory=list)
    duplicate_resolutions: list[dict] = Field(default_factory=list)
