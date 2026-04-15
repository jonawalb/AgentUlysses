"""Tests for opportunity validation."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent_ulysses.fetch.fetcher import FetchResult
from agent_ulysses.models import (
    ExclusionReason,
    Opportunity,
    OpportunityStatus,
    PriorityFlag,
)
from agent_ulysses.validate.validator import OpportunityValidator


def _make_fetcher_mock(head_status=200, head_success=True, get_content="", get_success=True):
    """Create a mock fetcher with configurable responses."""
    fetcher = AsyncMock()
    fetcher.head = AsyncMock(return_value=FetchResult(
        url="https://example.com",
        status_code=head_status,
        content="",
        headers={},
        elapsed_seconds=0.5,
        is_success=head_success,
    ))
    fetcher.get = AsyncMock(return_value=FetchResult(
        url="https://example.com",
        status_code=200 if get_success else 500,
        content=get_content,
        headers={"content-type": "text/html"},
        elapsed_seconds=1.0,
        is_success=get_success,
    ))
    return fetcher


@pytest.fixture
def validator_strict():
    fetcher = _make_fetcher_mock()
    return OpportunityValidator(
        fetcher=fetcher,
        deadline_cutoff=date(2026, 1, 1),
        require_live_url=True,
        require_deadline_or_rolling=True,
    )


class TestOpportunityValidator:
    """Tests for the validator."""

    @pytest.mark.asyncio
    async def test_valid_opportunity(self):
        fetcher = _make_fetcher_mock(get_content="<html>Apply now for this grant</html>")
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
        )
        opp = Opportunity(
            id="test:1",
            title="Valid Grant",
            sponsor="DOD",
            source_name="test",
            source_url="https://example.com/grant/1",
            deadline=date(2026, 6, 30),
            deadline_text="06/30/2026",
            status=OpportunityStatus.OPEN,
        )
        validated, excluded = await validator.validate(opp)
        assert excluded is None
        assert validated.validation is not None
        assert validated.validation.is_valid is True
        assert validated.validation.url_accessible is True

    @pytest.mark.asyncio
    async def test_dead_url_excluded(self):
        fetcher = _make_fetcher_mock(head_status=404, head_success=False)
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
            require_live_url=True,
        )
        opp = Opportunity(
            id="test:2",
            title="Dead Link Grant",
            sponsor="NSF",
            source_name="test",
            source_url="https://example.com/dead",
            deadline=date(2026, 6, 30),
        )
        validated, excluded = await validator.validate(opp)
        assert excluded is not None
        assert excluded.exclusion_reason == ExclusionReason.DEAD_LINK

    @pytest.mark.asyncio
    async def test_closed_page_detected(self):
        fetcher = _make_fetcher_mock(
            get_content="<html><p>This opportunity is closed</p></html>"
        )
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
        )
        opp = Opportunity(
            id="test:3",
            title="Closed Grant",
            sponsor="DHS",
            source_name="test",
            source_url="https://example.com/closed",
            deadline=date(2026, 6, 30),
            status=OpportunityStatus.OPEN,
        )
        validated, excluded = await validator.validate(opp)
        assert excluded is not None
        assert validated.status == OpportunityStatus.CLOSED
        assert excluded.exclusion_reason == ExclusionReason.CLOSED

    @pytest.mark.asyncio
    async def test_expired_deadline_excluded(self):
        fetcher = _make_fetcher_mock()
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
        )
        opp = Opportunity(
            id="test:4",
            title="Expired Grant",
            sponsor="NSF",
            source_name="test",
            source_url="https://example.com/expired",
            deadline=date(2025, 6, 30),
            deadline_text="06/30/2025",
        )
        validated, excluded = await validator.validate(opp)
        assert excluded is not None
        assert excluded.exclusion_reason == ExclusionReason.EXPIRED

    @pytest.mark.asyncio
    async def test_rolling_opportunity_passes(self):
        fetcher = _make_fetcher_mock(get_content="<html>Submit application</html>")
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
        )
        opp = Opportunity(
            id="test:5",
            title="Rolling Grant",
            sponsor="NSF",
            source_name="test",
            source_url="https://example.com/rolling",
            deadline_text="Rolling submissions accepted",
            status=OpportunityStatus.ROLLING,
        )
        validated, excluded = await validator.validate(opp)
        assert excluded is None
        assert PriorityFlag.ROLLING_OPPORTUNITY in validated.priority_flags

    @pytest.mark.asyncio
    async def test_ambiguous_deadline_flagged(self):
        fetcher = _make_fetcher_mock(get_content="<html>Apply now</html>")
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
            require_deadline_or_rolling=False,  # Don't exclude, just flag
            flag_ambiguous_deadlines=True,
        )
        opp = Opportunity(
            id="test:6",
            title="Ambiguous Grant",
            sponsor="DOD",
            source_name="test",
            source_url="https://example.com/ambiguous",
            deadline_text="TBD check website",
        )
        validated, excluded = await validator.validate(opp)
        assert PriorityFlag.AMBIGUOUS_DEADLINE in validated.priority_flags

    @pytest.mark.asyncio
    async def test_no_url_noted(self):
        fetcher = _make_fetcher_mock()
        validator = OpportunityValidator(
            fetcher=fetcher,
            deadline_cutoff=date(2026, 1, 1),
            require_live_url=False,  # Don't exclude for missing URL
        )
        opp = Opportunity(
            id="test:7",
            title="No URL Grant",
            sponsor="DOD",
            source_name="test",
            deadline=date(2026, 6, 30),
            status=OpportunityStatus.OPEN,
        )
        validated, excluded = await validator.validate(opp)
        assert validated.validation is not None
        assert "No source URL provided" in validated.validation.validation_notes
