"""Manual seed source adapter.

Loads pre-collected opportunities from a JSON seed file, e.g. from manual
SAM.gov web search results when the API quota is exhausted.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    OpportunityType,
)
from agent_ulysses.sources import register_source
from agent_ulysses.sources.base import BaseSourceAdapter

logger = logging.getLogger("agent_ulysses.sources.manual_seed")

_TYPE_MAP = {
    "grant": OpportunityType.GRANT,
    "contract": OpportunityType.CONTRACT,
    "baa": OpportunityType.BAA,
    "rfi": OpportunityType.RFI,
    "rfp": OpportunityType.RFP,
    "cooperative_agreement": OpportunityType.COOPERATIVE_AGREEMENT,
    "fellowship": OpportunityType.FELLOWSHIP,
    "prize_challenge": OpportunityType.PRIZE_CHALLENGE,
}

_STATUS_MAP = {
    "open": OpportunityStatus.OPEN,
    "closed": OpportunityStatus.CLOSED,
    "forecasted": OpportunityStatus.FORECASTED,
}


def _parse_date(val: Optional[str]):
    if not val:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(val.strip(), fmt).date()
        except ValueError:
            continue
    return None


@register_source("manual_seed")
class ManualSeedAdapter(BaseSourceAdapter):
    """Loads opportunities from a local JSON seed file."""

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        seed_path = self.source_config.get("seed_file", "")
        if not seed_path:
            self.logger.error("manual_seed: no 'seed_file' configured")
            return []

        path = Path(seed_path)
        if not path.is_absolute():
            # Relative to config directory or CWD
            for candidate in [Path.cwd() / path, Path.cwd() / "config" / path.name]:
                if candidate.exists():
                    path = candidate
                    break

        if not path.exists():
            self.logger.error("manual_seed: file not found: %s", path)
            return []

        with open(path) as f:
            items = json.load(f)

        self.logger.info("manual_seed: loaded %d opportunities from %s", len(items), path.name)

        opportunities: list[Opportunity] = []
        for item in items:
            opp_type = _TYPE_MAP.get(
                item.get("opportunity_type", "").lower(), OpportunityType.UNKNOWN
            )
            status = _STATUS_MAP.get(
                item.get("status", "").lower(), OpportunityStatus.UNKNOWN
            )
            deadline = _parse_date(item.get("deadline"))
            posted = _parse_date(item.get("posted_date"))

            opp = Opportunity(
                id=self._make_id(item.get("id", "")),
                title=item.get("title", ""),
                description=item.get("description"),
                sponsor=item.get("sponsor", self.display_name),
                sponsor_agency_code=item.get("sponsor_agency_code"),
                posted_date=posted,
                deadline=deadline,
                deadline_text=item.get("deadline_text"),
                close_date=deadline,
                status=status,
                opportunity_type=opp_type,
                award_ceiling=item.get("award_ceiling"),
                source_name=item.get("source_name", self.source_name),
                source_display_name=item.get("source_display_name", self.display_name),
                source_url=item.get("source_url", ""),
                application_url=item.get("source_url", ""),
                funding_opportunity_number=item.get("solicitation_number"),
                keywords_from_source=[],
                raw_data=item,
            )
            opportunities.append(opp)

        return opportunities
