"""Tests for relevance scoring and ranking."""

from datetime import date

import pytest

from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    OpportunityType,
    PriorityFlag,
)
from agent_ulysses.score.scorer import OpportunityScorer


@pytest.fixture
def scorer(keyword_families, profiles):
    return OpportunityScorer(
        profiles=profiles,
        keyword_families=keyword_families,
    )


class TestOpportunityScorer:
    """Tests for the scoring engine."""

    def test_high_relevance_opportunity(self, scorer):
        opp = Opportunity(
            id="test:1",
            title="Taiwan Strait Security Analysis and Indo-Pacific Deterrence Research",
            description="Research on cross-strait deterrence and strategic competition in the Indo-Pacific",
            sponsor="Department of Defense",
            source_name="test",
            source_url="https://example.com/1",
            deadline=date(2026, 3, 15),
            status=OpportunityStatus.OPEN,
            opportunity_type=OpportunityType.GRANT,
            award_ceiling=2000000.0,
            eligible_applicants="Universities and research institutions",
            keywords_from_source=["Taiwan", "deterrence", "Indo-Pacific"],
        )
        scored = scorer.score(opp)
        assert scored.relevance_score > 0.3
        assert scored.composite_score > 0.4
        assert len(scored.matched_profiles) > 0
        assert scored.relevance_rationale is not None
        assert scored.suggested_mason_fit is not None

    def test_low_relevance_opportunity(self, scorer):
        opp = Opportunity(
            id="test:2",
            title="Agricultural Subsidy Program for Corn Farmers",
            description="Subsidies for corn production in the midwest",
            sponsor="USDA",
            source_name="test",
            source_url="https://example.com/2",
            keywords_from_source=["agriculture", "corn"],
        )
        scored = scorer.score(opp)
        assert scored.relevance_score < 0.1
        assert scored.composite_score < 0.5

    def test_cyber_ai_relevance(self, scorer):
        opp = Opportunity(
            id="test:3",
            title="Artificial Intelligence for Cybersecurity Defense",
            description="Machine learning and AI policy for cyber defense",
            sponsor="NSF",
            source_name="test",
            keywords_from_source=["AI", "cybersecurity", "machine learning"],
        )
        scored = scorer.score(opp)
        assert scored.relevance_score > 0.2
        assert "cyber_ai_faculty" in scored.matched_profiles or len(scored.matched_keywords) > 0

    def test_time_sensitivity_urgent(self, scorer):
        opp = Opportunity(
            id="test:4",
            title="National security research grant",
            sponsor="DOD",
            source_name="test",
            deadline=date.today(),  # Due today
            keywords_from_source=["national security"],
        )
        scored = scorer.score(opp)
        # Time score should be very high for imminent deadline
        assert scored.composite_score > 0

    def test_sponsor_prestige(self, scorer):
        darpa_opp = Opportunity(
            id="test:5",
            title="DARPA defense research grant",
            sponsor="DARPA",
            source_name="test",
            keywords_from_source=["defense"],
        )
        unknown_opp = Opportunity(
            id="test:6",
            title="Unknown sponsor defense grant",
            sponsor="Random Foundation",
            source_name="test",
            keywords_from_source=["defense"],
        )
        darpa_scored = scorer.score(darpa_opp)
        unknown_scored = scorer.score(unknown_opp)
        # DARPA should have higher composite due to prestige
        assert darpa_scored.composite_score >= unknown_scored.composite_score

    def test_priority_flags_assigned(self, scorer):
        opp = Opportunity(
            id="test:7",
            title="Taiwan security and Indo-Pacific deterrence analysis",
            description="Cross-strait security with AI and cyber components",
            sponsor="Department of Defense",
            source_name="test",
            deadline=date(2026, 4, 1),
            award_ceiling=5000000,
            eligible_applicants="Higher education institutions",
            keywords_from_source=["Taiwan", "deterrence", "cybersecurity", "AI"],
        )
        scored = scorer.score(opp)
        # Should have at least one priority flag
        assert len(scored.priority_flags) > 0

    def test_ranking_order(self, scorer):
        opps = [
            Opportunity(
                id="low:1",
                title="General policy study",
                sponsor="Unknown",
                source_name="test",
            ),
            Opportunity(
                id="high:1",
                title="Taiwan security AI research for defense deterrence",
                description="Indo-Pacific cybersecurity and autonomous systems",
                sponsor="DARPA",
                source_name="test",
                deadline=date(2026, 5, 1),
                award_ceiling=3000000,
                keywords_from_source=["Taiwan", "AI", "cybersecurity", "defense"],
            ),
        ]
        ranked = scorer.rank(opps)
        assert ranked[0].id == "high:1"
        assert ranked[0].composite_score > ranked[1].composite_score

    def test_confidence_score(self, scorer):
        complete = Opportunity(
            id="test:8",
            title="Full Grant",
            description="Detailed description",
            sponsor="DOD",
            source_name="test",
            source_url="https://example.com",
            deadline=date(2026, 6, 1),
            award_ceiling=1000000,
            eligible_applicants="Universities",
        )
        sparse = Opportunity(
            id="test:9",
            title="Sparse Grant",
            sponsor="Unknown",
            source_name="test",
        )
        complete_scored = scorer.score(complete)
        sparse_scored = scorer.score(sparse)
        assert complete_scored.confidence_score > sparse_scored.confidence_score
