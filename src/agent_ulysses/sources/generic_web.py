"""Generic web scraper adapter for sources without APIs.

Configurable via sources.yaml with different parse strategies.
Used for DOD, DHS, State, NIST, foundations, and other web-only sources.
"""

import logging
import re
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from agent_ulysses.fetch.fetcher import FetchError
from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    OpportunityType,
)
from agent_ulysses.sources import register_source
from agent_ulysses.sources.base import BaseSourceAdapter

logger = logging.getLogger("agent_ulysses.sources.generic_web")


@register_source("generic_web")
class GenericWebAdapter(BaseSourceAdapter):
    """Configurable web scraper for sources without APIs.

    Supports multiple parse strategies configured in sources.yaml:
    - link_list: Extract links from a page that match funding-related patterns
    - sam_gov_web: Parse SAM.gov search result pages

    Each strategy attempts to extract opportunity-like links and metadata.
    """

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Scrape the source page for funding opportunity links.

        Args:
            keywords: Keywords for relevance filtering.

        Returns:
            List of opportunities found.
        """
        keyword_set = {kw.lower() for kw in keywords}
        strategy = self.search_config.get("parse_strategy", "link_list")

        self.logger.info(
            "Scraping %s (%s) with strategy '%s'",
            self.display_name,
            self.base_url,
            strategy,
        )

        try:
            result = await self.fetcher.get(
                self.base_url,
                rate_limit_delay=self.rate_limit_delay,
            )

            if not result.is_success:
                self.logger.warning(
                    "%s returned HTTP %d", self.display_name, result.status_code
                )
                return []

            soup = BeautifulSoup(result.content, "lxml")

            if strategy == "link_list":
                return self._parse_link_list(soup, keyword_set)
            elif strategy == "sam_gov_web":
                return self._parse_sam_gov_web(soup, keyword_set)
            else:
                self.logger.error(
                    "Unknown parse strategy '%s' for %s",
                    strategy,
                    self.source_name,
                )
                return []

        except FetchError as exc:
            self.logger.error(
                "%s fetch failed: %s", self.display_name, exc
            )
            return []
        except Exception as exc:
            self.logger.error(
                "%s parse error (%s): %s",
                self.display_name,
                type(exc).__name__,
                exc,
            )
            return []

    def _parse_link_list(
        self,
        soup: BeautifulSoup,
        keyword_set: set[str],
    ) -> list[Opportunity]:
        """Extract funding-related links from a general page.

        Looks for links whose text or surrounding context matches keywords,
        and whose URL pattern suggests a funding opportunity.

        Args:
            soup: Parsed HTML page.
            keyword_set: Keywords for relevance filtering.

        Returns:
            List of opportunities found.
        """
        opportunities: list[Opportunity] = []
        seen_urls: set[str] = set()

        # Configurable link selector
        link_selector = self.search_config.get("link_selector")

        if link_selector:
            links = soup.select(link_selector)
        else:
            links = soup.find_all("a", href=True)

        # Patterns that suggest funding/opportunity links
        funding_url_patterns = [
            r"grants?\.gov", r"sam\.gov", r"funding", r"opportunity",
            r"solicitation", r"rfp", r"rfi", r"baa", r"announcement",
            r"apply", r"proposal", r"competition", r"challenge",
            r"notice", r"award",
        ]
        funding_pattern = re.compile(
            "|".join(funding_url_patterns), re.IGNORECASE
        )

        for link in links:
            href = link.get("href", "")
            text = link.get_text(strip=True)

            if not text or len(text) < 5:
                continue

            # Normalize URL
            if href.startswith("/"):
                full_url = urljoin(self.base_url, href)
            elif href.startswith("http"):
                full_url = href
            else:
                full_url = urljoin(self.base_url, href)

            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            # Check if this looks like a funding link
            text_lower = text.lower()
            href_lower = href.lower()

            is_funding_link = bool(funding_pattern.search(href_lower + " " + text_lower))

            # Check keyword relevance
            context = text_lower
            parent = link.parent
            if parent:
                context += " " + parent.get_text(strip=True).lower()

            matched = [kw for kw in keyword_set if kw in context]

            # Include if it's a funding link OR has keyword matches
            if not is_funding_link and not matched:
                continue

            # Determine opportunity type from URL/text
            opp_type = OpportunityType.UNKNOWN
            if "baa" in text_lower or "baa" in href_lower:
                opp_type = OpportunityType.BAA
            elif "rfp" in text_lower or "rfp" in href_lower:
                opp_type = OpportunityType.RFP
            elif "rfi" in text_lower or "rfi" in href_lower:
                opp_type = OpportunityType.RFI
            elif "grant" in text_lower:
                opp_type = OpportunityType.GRANT
            elif "challenge" in text_lower or "prize" in text_lower:
                opp_type = OpportunityType.PRIZE_CHALLENGE
            elif "fellowship" in text_lower:
                opp_type = OpportunityType.FELLOWSHIP

            # Generate a stable ID from the URL
            opp_id = re.sub(r"[^a-zA-Z0-9]", "_", href)[-60:]

            opp = Opportunity(
                id=self._make_id(opp_id),
                title=text[:200],
                sponsor=self.display_name,
                status=OpportunityStatus.UNKNOWN,
                opportunity_type=opp_type,
                source_name=self.source_name,
                source_display_name=self.display_name,
                source_url=full_url,
                keywords_from_source=matched[:5],
            )
            opportunities.append(opp)

        self.logger.info(
            "%s link_list scrape: %d opportunities found from %d links",
            self.display_name,
            len(opportunities),
            len(links),
        )
        return opportunities

    def _parse_sam_gov_web(
        self,
        soup: BeautifulSoup,
        keyword_set: set[str],
    ) -> list[Opportunity]:
        """Parse SAM.gov web search results (for DARPA, etc.).

        Args:
            soup: Parsed SAM.gov search results page.
            keyword_set: Keywords for filtering.

        Returns:
            List of opportunities.
        """
        opportunities: list[Opportunity] = []

        # SAM.gov renders results dynamically, so HTML scraping is limited.
        # Log the limitation transparently.
        self.logger.warning(
            "%s: SAM.gov web results are dynamically rendered. "
            "HTML scraping may return no results. "
            "Consider using the SAM.gov API adapter instead.",
            self.display_name,
        )

        # Still attempt to find any static content
        for link in soup.find_all("a", href=True):
            text = link.get_text(strip=True)
            href = link.get("href", "")

            if not text or "/opp/" not in href:
                continue

            text_lower = text.lower()
            matched = [kw for kw in keyword_set if kw in text_lower]

            source_url = href if href.startswith("http") else f"https://sam.gov{href}"
            opp_id = href.split("/opp/")[-1].split("/")[0] if "/opp/" in href else text[:20]

            opp = Opportunity(
                id=self._make_id(opp_id),
                title=text[:200],
                sponsor=self.display_name,
                status=OpportunityStatus.UNKNOWN,
                opportunity_type=OpportunityType.BAA,
                source_name=self.source_name,
                source_display_name=self.display_name,
                source_url=source_url,
                keywords_from_source=matched[:5],
            )
            opportunities.append(opp)

        return opportunities
