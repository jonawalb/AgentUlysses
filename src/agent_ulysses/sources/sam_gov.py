"""SAM.gov source adapter.

Uses the SAM.gov Opportunities API to search for contract opportunities,
BAAs, RFPs, and other procurement notices.
API docs: https://open.gsa.gov/api/get-opportunities-public-api/
"""

import json
import logging
import os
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

logger = logging.getLogger("agent_ulysses.sources.sam_gov")

# SAM.gov opportunity types mapping
_NOTICE_TYPE_MAP = {
    "p": OpportunityType.RFP,        # Presolicitation
    "o": OpportunityType.CONTRACT,    # Solicitation
    "k": OpportunityType.BAA,         # Combined Synopsis/Solicitation
    "r": OpportunityType.RFI,         # Sources Sought
    "s": OpportunityType.CONTRACT,    # Special Notice
    "i": OpportunityType.RFI,         # Intent to Bundle
}


def _parse_sam_date(date_str: Optional[str]) -> Optional[date]:
    """Parse a SAM.gov date string.

    Args:
        date_str: Date in various formats from SAM API.

    Returns:
        Parsed date or None.
    """
    if not date_str:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d", "%m-%d-%Y"):
        try:
            return datetime.strptime(date_str.strip()[:19], fmt[:19] if "T" in date_str else fmt).date()
        except ValueError:
            continue
    return None


@register_source("sam_gov")
class SamGovAdapter(BaseSourceAdapter):
    """Adapter for the SAM.gov Opportunities API.

    Requires an API key set via ULYSSES_SAM_GOV_API_KEY environment variable.
    """

    def __init__(self, source_name: str, source_config: dict, fetcher):
        super().__init__(source_name, source_config, fetcher)
        self.api_key = os.environ.get(
            source_config.get("api_key_env", "ULYSSES_SAM_GOV_API_KEY"), ""
        )
        if not self.api_key:
            self.logger.warning(
                "SAM.gov API key not set (env: %s). "
                "This adapter will be skipped. "
                "Get a key at https://api.sam.gov/",
                source_config.get("api_key_env", "ULYSSES_SAM_GOV_API_KEY"),
            )

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Search SAM.gov for relevant contract opportunities.

        Args:
            keywords: Search terms to query.

        Returns:
            List of opportunities found.
        """
        if not self.api_key:
            self.logger.error(
                "SAM.gov adapter skipped: no API key configured. "
                "Set ULYSSES_SAM_GOV_API_KEY environment variable."
            )
            return []

        all_opportunities: list[Opportunity] = []
        seen_ids: set[str] = set()
        notice_types = self.search_config.get("notice_types", ["o", "k", "p", "r"])

        # Use broader search terms to stay under ~1000 req/day quota
        throttled = False
        posted_from = self.search_config.get("posted_from", "01/01/2025")

        for kw in keywords[:15]:  # Limit to ~15 terms like Agent Geronimo
            if throttled:
                self.logger.warning("SAM.gov throttled — skipping remaining keywords")
                break

            self.logger.info("Searching SAM.gov: '%s'", kw)

            try:
                params = {
                    "api_key": self.api_key,
                    "keyword": kw,
                    "ptype": ",".join(notice_types),
                    "limit": 100,
                    "postedFrom": posted_from,
                }

                result = await self.fetcher.get(
                    self.base_url,
                    params=params,
                    rate_limit_delay=self.rate_limit_delay,
                )

                if not result.is_success:
                    # Check if 429 body contains quota exhaustion info
                    if result.status_code == 429 or not result.is_success:
                        try:
                            err_data = json.loads(result.content)
                            if err_data.get("code") == "900804" or "throttled" in str(
                                err_data.get("message", "")
                            ).lower():
                                next_time = err_data.get(
                                    "nextAccessTime", "unknown"
                                )
                                self.logger.error(
                                    "SAM.gov daily quota exceeded — resets at %s",
                                    next_time,
                                )
                                throttled = True
                                continue
                        except (json.JSONDecodeError, AttributeError):
                            pass
                    self.logger.warning(
                        "SAM.gov API returned %d for '%s': %s",
                        result.status_code,
                        kw,
                        result.content[:200] if result.content else "no content",
                    )
                    continue

                data = json.loads(result.content)

                # Check for SAM.gov throttle response (code 900804)
                if data.get("code") == "900804" or "throttled" in str(
                    data.get("message", "")
                ).lower():
                    next_time = data.get("nextAccessTime", "unknown")
                    self.logger.error(
                        "SAM.gov API quota exceeded — resets at %s", next_time
                    )
                    throttled = True
                    continue

                opportunities_data = data.get("opportunitiesData", [])
                if not opportunities_data:
                    opportunities_data = (
                        data.get("_embedded", {}).get("results", [])
                    )

                self.logger.info(
                    "SAM.gov returned %d results for '%s'",
                    len(opportunities_data),
                    kw,
                )

                for item in opportunities_data:
                    notice_id = item.get("noticeId", "")
                    if not notice_id:
                        notice_id = item.get("solicitationNumber", "")
                    if not notice_id or notice_id in seen_ids:
                        continue
                    seen_ids.add(notice_id)

                    opp = self._parse_item(item)
                    if opp:
                        all_opportunities.append(opp)

            except FetchError as exc:
                # If we get 429 after retries, likely daily quota exhausted
                if exc.status_code == 429:
                    self.logger.error(
                        "SAM.gov daily quota likely exhausted (429 after retries). "
                        "Skipping remaining keywords."
                    )
                    throttled = True
                else:
                    self.logger.error(
                        "SAM.gov fetch failed for '%s': %s", kw, exc
                    )
            except json.JSONDecodeError as exc:
                self.logger.error("SAM.gov invalid JSON for '%s': %s", kw, exc)

        self.logger.info(
            "SAM.gov search complete: %d unique opportunities",
            len(all_opportunities),
        )
        return all_opportunities

    def _parse_item(self, item: dict) -> Optional[Opportunity]:
        """Parse a single SAM.gov result into an Opportunity.

        Args:
            item: Raw API result dict.

        Returns:
            Parsed Opportunity or None.
        """
        title = (item.get("title") or "").strip()
        if not title:
            return None

        notice_id = item.get("noticeId", "unknown")
        notice_type = (item.get("type") or "").lower()

        # Determine status
        active = item.get("active", "")
        if active == "Yes":
            status = OpportunityStatus.OPEN
        elif active == "No":
            status = OpportunityStatus.CLOSED
        else:
            status = OpportunityStatus.UNKNOWN

        # Parse dates
        posted = _parse_sam_date(item.get("postedDate"))
        response_deadline = _parse_sam_date(item.get("responseDeadLine"))

        # Build URL
        source_url = f"https://sam.gov/opp/{notice_id}/view"
        sol_number = item.get("solicitationNumber", "")

        # Agency — SAM.gov uses various key names
        department = (
            item.get("department/ind.agency")
            or item.get("departmentName")
            or item.get("department")
            or ""
        )
        sub_tier = item.get("subtierAgency") or item.get("subTierAgency", "")
        sponsor = department if department else "U.S. Government"

        return Opportunity(
            id=self._make_id(notice_id),
            title=title,
            description=item.get("description"),
            sponsor=sponsor,
            sponsor_agency_code=item.get("organizationType"),
            sub_agency=sub_tier if sub_tier else None,
            posted_date=posted,
            deadline=response_deadline,
            deadline_text=item.get("responseDeadLine"),
            status=status,
            opportunity_type=_NOTICE_TYPE_MAP.get(notice_type, OpportunityType.UNKNOWN),
            source_name=self.source_name,
            source_display_name=self.display_name,
            source_url=source_url,
            application_url=item.get("uiLink", source_url),
            funding_opportunity_number=sol_number if sol_number else None,
            keywords_from_source=[],
            raw_data=item,
        )
