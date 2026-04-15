"""Challenge.gov source adapter.

Searches the Challenge.gov API for active federal prize competitions.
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

logger = logging.getLogger("agent_ulysses.sources.challenge_gov")


@register_source("challenge_gov")
class ChallengeGovAdapter(BaseSourceAdapter):
    """Adapter for the Challenge.gov API.

    Fetches active prize competitions from the federal challenge platform.
    """

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Search Challenge.gov for relevant prize competitions.

        Args:
            keywords: Search keywords for relevance filtering.

        Returns:
            List of prize competition opportunities.
        """
        all_opportunities: list[Opportunity] = []
        keyword_set = {kw.lower() for kw in keywords}

        self.logger.info("Fetching Challenge.gov active challenges")

        try:
            result = await self.fetcher.get(
                self.base_url,
                params={"status": "open"},
                rate_limit_delay=self.rate_limit_delay,
            )

            if not result.is_success:
                self.logger.warning(
                    "Challenge.gov API returned %d", result.status_code
                )
                # Try alternate approach — fetch the page
                return await self._fallback_scrape(keyword_set)

            data = json.loads(result.content)
            challenges = data if isinstance(data, list) else data.get("collection", [])

            self.logger.info(
                "Challenge.gov returned %d challenges", len(challenges)
            )

            for challenge in challenges:
                opp = self._parse_challenge(challenge, keyword_set)
                if opp:
                    all_opportunities.append(opp)

        except FetchError as exc:
            self.logger.error("Challenge.gov fetch failed: %s", exc)
            return await self._fallback_scrape(keyword_set)
        except json.JSONDecodeError as exc:
            self.logger.error("Challenge.gov invalid JSON: %s", exc)

        self.logger.info(
            "Challenge.gov search complete: %d relevant challenges",
            len(all_opportunities),
        )
        return all_opportunities

    async def _fallback_scrape(self, keyword_set: set[str]) -> list[Opportunity]:
        """Fallback to scraping Challenge.gov listing page.

        Args:
            keyword_set: Keywords for filtering.

        Returns:
            List of opportunities from HTML scrape.
        """
        self.logger.info("Falling back to Challenge.gov HTML scrape")
        try:
            from bs4 import BeautifulSoup

            result = await self.fetcher.get(
                "https://www.challenge.gov/?state=open",
                rate_limit_delay=self.rate_limit_delay,
            )
            if not result.is_success:
                self.logger.error(
                    "Challenge.gov fallback scrape failed: HTTP %d",
                    result.status_code,
                )
                return []

            soup = BeautifulSoup(result.content, "lxml")
            opportunities: list[Opportunity] = []

            # Look for challenge cards/links
            for link in soup.find_all("a", href=True):
                text = link.get_text(strip=True)
                href = link.get("href", "")
                if not text or len(text) < 10:
                    continue
                if "/challenge/" not in href:
                    continue

                text_lower = text.lower()
                matched = [kw for kw in keyword_set if kw in text_lower]
                if not matched:
                    continue

                source_url = href if href.startswith("http") else f"https://www.challenge.gov{href}"
                opp_id = href.split("/")[-1].split("?")[0]

                opportunities.append(Opportunity(
                    id=self._make_id(opp_id or text[:20]),
                    title=text,
                    sponsor="U.S. Government (Challenge.gov)",
                    status=OpportunityStatus.OPEN,
                    opportunity_type=OpportunityType.PRIZE_CHALLENGE,
                    source_name=self.source_name,
                    source_display_name=self.display_name,
                    source_url=source_url,
                    keywords_from_source=matched[:5],
                ))

            return opportunities

        except Exception as exc:
            self.logger.error("Challenge.gov fallback scrape error: %s", exc)
            return []

    def _parse_challenge(
        self, challenge: dict, keyword_set: set[str]
    ) -> Optional[Opportunity]:
        """Parse a single Challenge.gov API result.

        Args:
            challenge: Raw API challenge dict.
            keyword_set: Keywords for relevance check.

        Returns:
            Parsed Opportunity or None if not relevant.
        """
        title = (challenge.get("title") or "").strip()
        if not title:
            return None

        # Check relevance
        search_text = f"{title} {challenge.get('tagline', '')} {challenge.get('description', '')}".lower()
        matched = [kw for kw in keyword_set if kw in search_text]

        if not matched:
            return None

        # Parse dates
        end_date = None
        end_str = challenge.get("endDate") or challenge.get("end_date")
        if end_str:
            try:
                end_date = datetime.fromisoformat(end_str.replace("Z", "+00:00")).date()
            except (ValueError, AttributeError):
                pass

        # Determine status
        status_raw = (challenge.get("status") or "").lower()
        if status_raw in ("open", "active"):
            status = OpportunityStatus.OPEN
        elif status_raw == "closed":
            status = OpportunityStatus.CLOSED
        else:
            status = OpportunityStatus.UNKNOWN

        challenge_id = str(challenge.get("id", title[:20]))
        slug = challenge.get("slug") or challenge.get("challengeUrl") or challenge_id

        # Build URL
        if slug.startswith("http"):
            source_url = slug
        else:
            source_url = f"https://www.challenge.gov/challenge/{slug}/"

        # Prize amount
        prize_total = None
        prize_str = challenge.get("prizes") or challenge.get("prize_total")
        if prize_str:
            try:
                prize_total = float(str(prize_str).replace(",", "").replace("$", ""))
            except (ValueError, TypeError):
                pass

        return Opportunity(
            id=self._make_id(challenge_id),
            title=title,
            description=challenge.get("tagline") or challenge.get("description"),
            sponsor=challenge.get("agency") or "U.S. Government",
            sponsor_agency_code=challenge.get("agencyName"),
            deadline=end_date,
            deadline_text=end_str,
            status=status,
            opportunity_type=OpportunityType.PRIZE_CHALLENGE,
            award_ceiling=prize_total,
            estimated_total_funding=prize_total,
            source_name=self.source_name,
            source_display_name=self.display_name,
            source_url=source_url,
            keywords_from_source=matched[:5],
            raw_data=challenge,
        )
