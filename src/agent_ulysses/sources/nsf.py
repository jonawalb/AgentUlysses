"""NSF source adapter.

Searches NSF funding opportunities via the NSF website.
NSF does not have a simple keyword search API for active funding,
so this uses the public-facing opportunities page.
"""

import json
import logging
import re
from datetime import date, datetime
from typing import Optional

from bs4 import BeautifulSoup

from agent_ulysses.fetch.fetcher import FetchError
from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    OpportunityType,
)
from agent_ulysses.sources import register_source
from agent_ulysses.sources.base import BaseSourceAdapter

logger = logging.getLogger("agent_ulysses.sources.nsf")

# NSF program/directorate codes relevant to our search
_NSF_RELEVANT_DIRECTORATES = [
    "SBE",   # Social, Behavioral, and Economic Sciences
    "CISE",  # Computer and Information Science and Engineering
    "ENG",   # Engineering
    "TIP",   # Technology, Innovation, and Partnerships
    "OD",    # Office of the Director
]


@register_source("nsf")
class NSFAdapter(BaseSourceAdapter):
    """Adapter for NSF funding opportunities.

    Scrapes the NSF funding opportunities page and filters for relevance.
    """

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Search NSF for relevant funding opportunities.

        Args:
            keywords: Search terms (used for relevance filtering after fetch).

        Returns:
            List of relevant opportunities.
        """
        all_opportunities: list[Opportunity] = []
        opportunities_url = self.source_config.get(
            "opportunities_url",
            "https://new.nsf.gov/funding/opportunities",
        )

        self.logger.info("Fetching NSF opportunities page: %s", opportunities_url)

        try:
            result = await self.fetcher.get(
                opportunities_url,
                rate_limit_delay=self.rate_limit_delay,
            )

            if not result.is_success:
                self.logger.error(
                    "NSF page returned HTTP %d", result.status_code
                )
                return []

            soup = BeautifulSoup(result.content, "lxml")
            opportunities = self._parse_opportunities_page(soup, keywords)
            all_opportunities.extend(opportunities)

        except FetchError as exc:
            self.logger.error("NSF fetch failed: %s", exc)
        except Exception as exc:
            self.logger.error(
                "NSF parsing error: %s: %s", type(exc).__name__, exc
            )

        # Also search via NSF award search for recent program announcements
        for kw in keywords[:10]:
            try:
                search_url = (
                    "https://www.nsf.gov/awardsearch/advancedSearchResult"
                    f"?PIId=&PIFirstName=&PILastName=&PIOrganization=george+mason"
                    f"&PIState=&PIZip=&PICountry=us"
                    f"&ProgOrganization=&ProgEleCode=&BooleanElement=All"
                    f"&ProgRefCode=&BooleanRef=All"
                    f"&Program=&ProgOfficer=&Keyword={kw.replace(' ', '+')}"
                    f"&AwardNumberOperator=&AwardAmount=&AwardInstrument="
                    f"&ActiveAwards=true&OriginalAwardDateOperator="
                    f"&StartDateOperator=&ExpDateOperator="
                )
                # We just log that we searched — actual parsing of award search
                # results would require significant HTML parsing that may break.
                # For now, the opportunities page is the primary source.
                self.logger.debug("NSF award search URL built for: %s", kw)

            except Exception as exc:
                self.logger.debug("NSF award search skip for '%s': %s", kw, exc)

        self.logger.info(
            "NSF search complete: %d opportunities found", len(all_opportunities)
        )
        return all_opportunities

    def _parse_opportunities_page(
        self,
        soup: BeautifulSoup,
        keywords: list[str],
    ) -> list[Opportunity]:
        """Parse the NSF funding opportunities page.

        Args:
            soup: Parsed HTML.
            keywords: Keywords for relevance filtering.

        Returns:
            List of parsed opportunities.
        """
        opportunities: list[Opportunity] = []
        keyword_set = {kw.lower() for kw in keywords}

        # Look for opportunity listings — NSF uses various HTML structures
        # Try common patterns
        links = soup.find_all("a", href=True)

        for link in links:
            href = link.get("href", "")
            text = link.get_text(strip=True)

            # Filter for funding opportunity links
            if not text or len(text) < 10:
                continue

            # NSF opportunity links typically contain these patterns
            is_opportunity_link = any(
                pattern in href.lower()
                for pattern in [
                    "/funding/opportunities/",
                    "nsf.gov/pubs/",
                    "nsf.gov/funding/pgm_summ",
                    "/pd/",
                ]
            )

            if not is_opportunity_link:
                continue

            # Check relevance against keywords
            text_lower = text.lower()
            matched = [kw for kw in keyword_set if kw in text_lower]
            if not matched:
                # Also check surrounding context
                parent = link.parent
                if parent:
                    context = parent.get_text(strip=True).lower()
                    matched = [kw for kw in keyword_set if kw in context]

            if not matched:
                continue

            # Normalize URL
            if href.startswith("/"):
                source_url = f"https://new.nsf.gov{href}"
            elif not href.startswith("http"):
                source_url = f"https://new.nsf.gov/{href}"
            else:
                source_url = href

            opp_id = href.split("/")[-1].split("?")[0] or text[:20].replace(" ", "_")

            opp = Opportunity(
                id=self._make_id(opp_id),
                title=text,
                sponsor="National Science Foundation",
                sponsor_agency_code="NSF",
                status=OpportunityStatus.OPEN,
                opportunity_type=OpportunityType.GRANT,
                source_name=self.source_name,
                source_display_name=self.display_name,
                source_url=source_url,
                keywords_from_source=matched[:5],
            )
            opportunities.append(opp)

        return opportunities
