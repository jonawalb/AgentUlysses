"""Grants.gov source adapter.

Uses the Grants.gov REST API to search for federal funding opportunities.
API docs: https://api.grants.gov/
"""

import json
import logging
from datetime import date, datetime
from typing import Optional

from agent_ulysses.fetch.fetcher import FetchError
from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    OpportunityType,
)
from agent_ulysses.sources import register_source
from agent_ulysses.sources.base import BaseSourceAdapter

logger = logging.getLogger("agent_ulysses.sources.grants_gov")

# Grants.gov API endpoint for opportunity search
# See: https://grants.gov/api/api-guide
_SEARCH_URL = "https://api.grants.gov/v1/api/search2"

# Map Grants.gov funding instrument types to our OpportunityType
_INSTRUMENT_MAP = {
    "G": OpportunityType.GRANT,
    "CA": OpportunityType.COOPERATIVE_AGREEMENT,
    "PC": OpportunityType.PRIZE_CHALLENGE,
    "O": OpportunityType.OTHER,
}

# Map Grants.gov opportunity status to our status
_STATUS_MAP = {
    "posted": OpportunityStatus.OPEN,
    "forecasted": OpportunityStatus.FORECASTED,
    "closed": OpportunityStatus.CLOSED,
    "archived": OpportunityStatus.ARCHIVED,
}


def _parse_grants_gov_date(date_str: Optional[str]) -> Optional[date]:
    """Parse a date string from Grants.gov API response.

    Args:
        date_str: Date string in various formats.

    Returns:
        Parsed date or None.
    """
    if not date_str:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    logger.debug("Could not parse Grants.gov date: '%s'", date_str)
    return None


@register_source("grants_gov")
class GrantsGovAdapter(BaseSourceAdapter):
    """Adapter for the Grants.gov REST API.

    Searches for opportunities by keyword across configured agencies,
    filtered by funding instrument type and eligibility.
    """

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Search Grants.gov for relevant opportunities.

        Args:
            keywords: Search terms to query.

        Returns:
            List of opportunities found.
        """
        all_opportunities: list[Opportunity] = []
        seen_ids: set[str] = set()

        agencies = self.search_config.get("agencies", [])
        status_filter = self.search_config.get("status_filter", "posted")

        # Search with batches of keywords to avoid overly broad queries
        keyword_batches = _batch_keywords(keywords, batch_size=3)

        for batch in keyword_batches:
            query_text = " ".join(batch)
            self.logger.info("Searching Grants.gov: '%s'", query_text[:100])

            try:
                # Grants.gov search2 API uses POST with JSON body
                # See: https://grants.gov/api/common/search2
                request_body: dict = {
                    "keyword": query_text,
                    "oppStatuses": status_filter,  # "posted", "forecasted|posted", etc.
                    "rows": 50,
                }

                result = await self.fetcher.post_json(
                    _SEARCH_URL,
                    json_body=request_body,
                    rate_limit_delay=self.rate_limit_delay,
                )

                if not result.is_success:
                    self.logger.warning(
                        "Grants.gov API returned %d for query '%s'",
                        result.status_code,
                        query_text[:50],
                    )
                    continue

                data = json.loads(result.content)
                # Response structure: {data: {oppHits: [...], hitCount: N}}
                inner = data.get("data", data)  # Fallback to top level
                hits = inner.get("oppHits", [])
                hit_count = inner.get("hitCount", len(hits))

                self.logger.info(
                    "Grants.gov returned %d hits (of %d total) for '%s'",
                    len(hits),
                    hit_count,
                    query_text[:50],
                )

                for hit in hits:
                    opp_id = str(hit.get("id", ""))
                    if not opp_id or opp_id in seen_ids:
                        continue
                    seen_ids.add(opp_id)

                    opp = self._parse_hit(hit)
                    if opp:
                        all_opportunities.append(opp)

            except FetchError as exc:
                self.logger.error(
                    "Grants.gov fetch failed for '%s': %s",
                    query_text[:50],
                    exc,
                )
            except json.JSONDecodeError as exc:
                self.logger.error(
                    "Grants.gov returned invalid JSON for '%s': %s",
                    query_text[:50],
                    exc,
                )

        self.logger.info(
            "Grants.gov search complete: %d unique opportunities found",
            len(all_opportunities),
        )
        return all_opportunities

    def _parse_hit(self, hit: dict) -> Optional[Opportunity]:
        """Parse a single Grants.gov search result into an Opportunity.

        Args:
            hit: Raw API hit dict.

        Returns:
            Parsed Opportunity or None if essential fields are missing.
        """
        opp_id = str(hit.get("id", ""))
        title = hit.get("title", "").strip()

        if not title:
            self.logger.debug("Skipping hit with no title: %s", opp_id)
            return None

        # Parse dates
        close_date = _parse_grants_gov_date(hit.get("closeDate"))
        open_date = _parse_grants_gov_date(hit.get("openDate"))
        archive_date = _parse_grants_gov_date(hit.get("archiveDate"))

        # Map status
        status_raw = (hit.get("oppStatus") or "").lower()
        status = _STATUS_MAP.get(status_raw, OpportunityStatus.UNKNOWN)

        # Map funding instrument
        instrument_raw = hit.get("fundingInstrumentType") or ""
        opp_type = _INSTRUMENT_MAP.get(instrument_raw, OpportunityType.UNKNOWN)

        # Build URL
        opp_number = hit.get("number", "")
        source_url = f"https://www.grants.gov/search-results-detail/{opp_id}"

        # Parse award amounts
        award_ceiling = _safe_float(hit.get("awardCeiling"))
        award_floor = _safe_float(hit.get("awardFloor"))
        total_funding = _safe_float(hit.get("estimatedTotalProgramFunding"))

        # Agency info
        agency = hit.get("agencyCode", "")
        sub_agency = hit.get("subAgencyCode", "")
        sponsor = hit.get("agency", agency)

        # CFDA numbers
        cfda = hit.get("cfdaList", [])
        cfda_numbers = [str(c) for c in cfda] if cfda else []

        return Opportunity(
            id=self._make_id(opp_id),
            title=title,
            description=hit.get("synopsis", None),
            sponsor=sponsor,
            sponsor_agency_code=agency,
            sub_agency=sub_agency if sub_agency else None,
            posted_date=open_date,
            deadline=close_date,
            deadline_text=hit.get("closeDate"),
            close_date=close_date,
            status=status,
            opportunity_type=opp_type,
            award_ceiling=award_ceiling,
            award_floor=award_floor,
            estimated_total_funding=total_funding,
            eligible_applicants=hit.get("eligibleApplicants", None),
            source_name=self.source_name,
            source_display_name=self.display_name,
            source_url=source_url,
            application_url=source_url,
            funding_opportunity_number=opp_number if opp_number else None,
            cfda_numbers=cfda_numbers,
            keywords_from_source=_extract_keywords_from_text(
                f"{title} {hit.get('synopsis', '')}"
            ),
            raw_data=hit,
        )


def _safe_float(value) -> Optional[float]:
    """Safely convert a value to float."""
    if value is None:
        return None
    try:
        f = float(value)
        return f if f > 0 else None
    except (ValueError, TypeError):
        return None


def _batch_keywords(keywords: list[str], batch_size: int = 3) -> list[list[str]]:
    """Split keywords into batches for API queries.

    Args:
        keywords: Full keyword list.
        batch_size: Keywords per batch.

    Returns:
        List of keyword batches.
    """
    return [
        keywords[i : i + batch_size]
        for i in range(0, len(keywords), batch_size)
    ]


def _extract_keywords_from_text(text: str) -> list[str]:
    """Extract notable keywords from opportunity text for matching.

    Simple extraction — no NLP, just looks for known domain terms.
    """
    text_lower = text.lower()
    domain_terms = [
        "cybersecurity", "artificial intelligence", "machine learning",
        "national security", "defense", "intelligence", "deterrence",
        "Indo-Pacific", "Taiwan", "China", "resilience", "homeland",
        "cyber", "AI", "autonomous", "wargaming", "disinformation",
        "governance", "policy", "innovation", "maritime",
    ]
    found = [t for t in domain_terms if t.lower() in text_lower]
    return found[:10]
