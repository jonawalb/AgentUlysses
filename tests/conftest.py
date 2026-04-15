"""Shared test fixtures for Agent Ulysses tests."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    OpportunityType,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_opportunities() -> list[Opportunity]:
    """Load sample opportunities from fixtures."""
    with open(FIXTURES_DIR / "sample_opportunities.json") as f:
        data = json.load(f)

    opportunities = []
    for item in data:
        opp = Opportunity(
            id=item["id"],
            title=item["title"],
            description=item.get("description"),
            sponsor=item.get("sponsor", "Unknown"),
            sponsor_agency_code=item.get("sponsor_agency_code"),
            posted_date=date.fromisoformat(item["posted_date"]) if item.get("posted_date") else None,
            deadline=date.fromisoformat(item["deadline"]) if item.get("deadline") else None,
            deadline_text=item.get("deadline_text"),
            status=OpportunityStatus(item.get("status", "unknown")),
            opportunity_type=OpportunityType(item.get("opportunity_type", "unknown")),
            award_ceiling=item.get("award_ceiling"),
            award_floor=item.get("award_floor"),
            estimated_total_funding=item.get("estimated_total_funding"),
            eligible_applicants=item.get("eligible_applicants"),
            source_name=item.get("source_name", "test"),
            source_display_name=item.get("source_display_name"),
            source_url=item.get("source_url"),
            keywords_from_source=item.get("keywords_from_source", []),
        )
        opportunities.append(opp)

    return opportunities


@pytest.fixture
def keyword_families() -> dict:
    """Sample keyword families for testing."""
    return {
        "national_security": {
            "primary": ["national security", "defense research"],
            "synonyms": ["national defense", "security policy"],
        },
        "ai_and_technology": {
            "primary": ["artificial intelligence", "machine learning"],
            "synonyms": ["AI policy", "deep learning"],
        },
        "cyber": {
            "primary": ["cybersecurity", "cyber defense"],
            "synonyms": ["information security", "network defense"],
        },
        "indo_pacific": {
            "primary": ["Indo-Pacific security", "Taiwan security"],
            "synonyms": ["cross-strait relations", "PRC military", "Indo-Pacific", "Taiwan"],
        },
        "deterrence_and_strategy": {
            "primary": ["deterrence", "strategic competition"],
            "synonyms": ["arms control", "nuclear policy", "escalation dynamics"],
        },
    }


@pytest.fixture
def profiles() -> dict:
    """Sample Mason profiles for testing."""
    return {
        "taiwan_security_monitor": {
            "display_name": "Taiwan Security Monitor",
            "keyword_families": ["indo_pacific", "deterrence_and_strategy"],
            "keywords": ["Taiwan", "cross-strait", "Indo-Pacific", "deterrence"],
            "relevance_template": "Strong fit for TSM: {matched_themes}.",
            "recipient_type": "center",
        },
        "cyber_ai_faculty": {
            "display_name": "Cyber and AI Faculty",
            "keyword_families": ["ai_and_technology", "cyber"],
            "keywords": ["artificial intelligence", "cybersecurity", "AI policy"],
            "relevance_template": "Relevant for cyber/AI faculty: {matched_themes}.",
            "recipient_type": "faculty_pi",
        },
    }
