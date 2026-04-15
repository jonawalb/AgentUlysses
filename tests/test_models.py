"""Tests for data models."""

from datetime import date, datetime

import pytest

from agent_ulysses.models import (
    ExcludedOpportunity,
    ExclusionReason,
    Opportunity,
    OpportunityStatus,
    OpportunityType,
    PriorityFlag,
    ValidationResult,
)


class TestOpportunity:
    """Tests for the Opportunity model."""

    def test_create_minimal(self):
        opp = Opportunity(
            id="test:1",
            title="Test Grant",
            sponsor="NSF",
            source_name="test",
        )
        assert opp.id == "test:1"
        assert opp.title == "Test Grant"
        assert opp.status == OpportunityStatus.UNKNOWN
        assert opp.relevance_score == 0.0
        assert opp.matched_keywords == []

    def test_create_full(self):
        opp = Opportunity(
            id="grants_gov:12345",
            title="AI for Defense",
            description="Research on AI",
            sponsor="DOD",
            sponsor_agency_code="DOD",
            posted_date=date(2026, 1, 15),
            deadline=date(2026, 6, 30),
            deadline_text="06/30/2026",
            status=OpportunityStatus.OPEN,
            opportunity_type=OpportunityType.GRANT,
            award_ceiling=5000000.0,
            source_name="grants_gov",
            source_url="https://example.com/12345",
        )
        assert opp.deadline == date(2026, 6, 30)
        assert opp.award_ceiling == 5000000.0
        assert opp.status == OpportunityStatus.OPEN

    def test_relevance_score_bounds(self):
        opp = Opportunity(
            id="test:1",
            title="Test",
            sponsor="NSF",
            source_name="test",
            relevance_score=0.95,
        )
        assert 0.0 <= opp.relevance_score <= 1.0

    def test_serialization(self):
        opp = Opportunity(
            id="test:1",
            title="Test Grant",
            sponsor="NSF",
            source_name="test",
            deadline=date(2026, 6, 30),
        )
        data = opp.model_dump()
        assert data["id"] == "test:1"
        assert data["deadline"] == date(2026, 6, 30)

    def test_priority_flags_list(self):
        opp = Opportunity(
            id="test:1",
            title="Test",
            sponsor="NSF",
            source_name="test",
            priority_flags=[PriorityFlag.HIGH_PRIORITY, PriorityFlag.ROLLING_OPPORTUNITY],
        )
        assert PriorityFlag.HIGH_PRIORITY in opp.priority_flags
        assert len(opp.priority_flags) == 2


class TestValidationResult:
    """Tests for ValidationResult model."""

    def test_valid_result(self):
        v = ValidationResult(
            is_valid=True,
            url_accessible=True,
            url_status_code=200,
            deadline_verified=True,
            deadline_is_future=True,
        )
        assert v.is_valid is True
        assert v.exclusion_reason is None

    def test_invalid_result(self):
        v = ValidationResult(
            is_valid=False,
            url_accessible=False,
            url_status_code=404,
            exclusion_reason=ExclusionReason.DEAD_LINK,
            validation_notes=["URL returned 404"],
        )
        assert v.is_valid is False
        assert v.exclusion_reason == ExclusionReason.DEAD_LINK


class TestExcludedOpportunity:
    """Tests for ExcludedOpportunity model."""

    def test_create(self):
        exc = ExcludedOpportunity(
            title="Expired Grant",
            sponsor="DOD",
            source_name="grants_gov",
            exclusion_reason=ExclusionReason.EXPIRED,
            exclusion_detail="Deadline 2025-12-31 before cutoff",
        )
        assert exc.exclusion_reason == ExclusionReason.EXPIRED
