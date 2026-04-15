"""Opportunity validator — verifies URLs, deadlines, and active status.

Never fabricates data. If verification fails, marks accordingly.
"""

import logging
from datetime import date, datetime
from typing import Optional

from dateutil import parser as date_parser

from agent_ulysses.fetch.fetcher import FetchError, Fetcher
from agent_ulysses.models import (
    ExcludedOpportunity,
    ExclusionReason,
    Opportunity,
    OpportunityStatus,
    PriorityFlag,
    ValidationResult,
)

logger = logging.getLogger("agent_ulysses.validate")

# Keywords that suggest a page is an archived or closed notice
_CLOSED_INDICATORS = [
    "this opportunity is closed",
    "this solicitation has been archived",
    "this notice has expired",
    "opportunity closed",
    "deadline has passed",
    "applications are no longer being accepted",
    "this program is no longer active",
    "this funding opportunity is closed",
    "archived notice",
]

_ACTIVE_INDICATORS = [
    "apply now",
    "submit application",
    "applications are open",
    "currently accepting",
    "open for submissions",
    "accepting proposals",
]


def parse_deadline(raw: Optional[str]) -> tuple[Optional[date], bool]:
    """Attempt to parse a deadline string into a date.

    Args:
        raw: Raw deadline text from the opportunity source.

    Returns:
        Tuple of (parsed_date or None, is_ambiguous).
    """
    if not raw:
        return None, True

    raw_lower = raw.strip().lower()

    # Check for rolling/open-ended indicators
    rolling_keywords = [
        "rolling", "open", "continuous", "ongoing", "no deadline",
        "until funds are exhausted", "open until further notice",
        "multiple deadlines", "quarterly",
    ]
    if any(kw in raw_lower for kw in rolling_keywords):
        return None, False  # Not ambiguous — it's explicitly rolling

    try:
        parsed = date_parser.parse(raw, fuzzy=True)
        return parsed.date(), False
    except (ValueError, OverflowError):
        logger.debug("Could not parse deadline: '%s'", raw)
        return None, True


class OpportunityValidator:
    """Validates opportunities against configurable criteria.

    Args:
        fetcher: HTTP fetcher for URL checks.
        deadline_cutoff: Minimum deadline date for inclusion.
        require_live_url: Whether to require HTTP 200 from source URL.
        require_deadline_or_rolling: Whether a deadline or rolling status is required.
        flag_ambiguous_deadlines: Whether to flag unparseable deadlines.
    """

    def __init__(
        self,
        fetcher: Fetcher,
        deadline_cutoff: date,
        require_live_url: bool = True,
        require_deadline_or_rolling: bool = True,
        flag_ambiguous_deadlines: bool = True,
    ):
        self.fetcher = fetcher
        self.deadline_cutoff = deadline_cutoff
        self.require_live_url = require_live_url
        self.require_deadline_or_rolling = require_deadline_or_rolling
        self.flag_ambiguous_deadlines = flag_ambiguous_deadlines

    async def validate(self, opp: Opportunity) -> tuple[Opportunity, Optional[ExcludedOpportunity]]:
        """Validate a single opportunity.

        Checks URL accessibility, deadline validity, and status.
        Mutates the opportunity's validation field and priority flags.

        Args:
            opp: The opportunity to validate.

        Returns:
            Tuple of (updated opportunity, ExcludedOpportunity or None).
            If the second element is not None, the opportunity should be excluded.
        """
        notes: list[str] = []
        url_accessible = False
        url_status_code: Optional[int] = None
        deadline_verified = False
        deadline_is_future = False
        deadline_is_ambiguous = False
        page_content_lower = ""

        # --- Step 1: URL check ---
        if opp.source_url:
            try:
                result = await self.fetcher.head(opp.source_url)
                url_accessible = result.is_success
                url_status_code = result.status_code
                if not url_accessible:
                    notes.append(
                        f"URL returned HTTP {result.status_code}: {opp.source_url}"
                    )
                    logger.warning(
                        "URL check failed for '%s': HTTP %d",
                        opp.title[:60],
                        result.status_code,
                    )
            except FetchError as exc:
                notes.append(f"URL inaccessible: {exc}")
                logger.warning("URL inaccessible for '%s': %s", opp.title[:60], exc)
        else:
            notes.append("No source URL provided")

        # If URL is accessible, do a full GET to check page content for closed indicators
        if url_accessible and opp.source_url:
            try:
                full_result = await self.fetcher.get(opp.source_url)
                if full_result.is_success:
                    page_content_lower = full_result.content.lower()
            except FetchError:
                pass  # Already have HEAD success, this is supplementary

        # --- Step 2: Check for closed/archived indicators on page ---
        if page_content_lower:
            for indicator in _CLOSED_INDICATORS:
                if indicator in page_content_lower:
                    notes.append(f"Page contains closed indicator: '{indicator}'")
                    opp.status = OpportunityStatus.CLOSED
                    logger.info(
                        "Opportunity '%s' appears CLOSED (page indicator: '%s')",
                        opp.title[:60],
                        indicator,
                    )
                    break

            for indicator in _ACTIVE_INDICATORS:
                if indicator in page_content_lower:
                    notes.append(f"Page contains active indicator: '{indicator}'")
                    break

        # --- Step 3: Deadline validation ---
        parsed_deadline, is_ambiguous = parse_deadline(
            opp.deadline_text or (opp.deadline.isoformat() if opp.deadline else None)
        )

        if parsed_deadline:
            opp.deadline = parsed_deadline
            deadline_verified = True
            deadline_is_future = parsed_deadline >= self.deadline_cutoff
            if not deadline_is_future:
                notes.append(
                    f"Deadline {parsed_deadline} is before cutoff {self.deadline_cutoff}"
                )
        elif opp.status == OpportunityStatus.ROLLING:
            deadline_verified = True
            deadline_is_future = True
            notes.append("Rolling/open-ended opportunity — no fixed deadline")
        elif is_ambiguous:
            deadline_is_ambiguous = True
            notes.append(
                f"Could not parse deadline from: '{opp.deadline_text}'"
            )

        # --- Step 4: Build validation result ---
        # Determine if opportunity should be excluded
        exclusion_reason: Optional[ExclusionReason] = None

        if self.require_live_url and not url_accessible and opp.source_url:
            exclusion_reason = ExclusionReason.DEAD_LINK
        elif opp.status == OpportunityStatus.CLOSED:
            exclusion_reason = ExclusionReason.CLOSED
        elif opp.status == OpportunityStatus.ARCHIVED:
            exclusion_reason = ExclusionReason.ARCHIVED
        elif deadline_verified and not deadline_is_future:
            exclusion_reason = ExclusionReason.EXPIRED
        elif (
            self.require_deadline_or_rolling
            and not deadline_verified
            and not deadline_is_ambiguous
            and opp.status != OpportunityStatus.ROLLING
        ):
            exclusion_reason = ExclusionReason.NO_DEADLINE

        is_valid = exclusion_reason is None

        opp.validation = ValidationResult(
            is_valid=is_valid,
            url_accessible=url_accessible,
            url_status_code=url_status_code,
            deadline_verified=deadline_verified,
            deadline_is_future=deadline_is_future,
            deadline_is_ambiguous=deadline_is_ambiguous,
            status_verified=opp.status != OpportunityStatus.UNKNOWN,
            exclusion_reason=exclusion_reason,
            validation_notes=notes,
        )

        # --- Step 5: Set priority flags based on validation ---
        if deadline_is_ambiguous and self.flag_ambiguous_deadlines:
            opp.priority_flags.append(PriorityFlag.AMBIGUOUS_DEADLINE)
            # Don't exclude ambiguous deadlines, flag for human review
            if is_valid:
                opp.priority_flags.append(PriorityFlag.NEEDS_HUMAN_REVIEW)

        if opp.status == OpportunityStatus.ROLLING:
            opp.priority_flags.append(PriorityFlag.ROLLING_OPPORTUNITY)

        # Build excluded record if needed
        excluded_record: Optional[ExcludedOpportunity] = None
        if not is_valid:
            excluded_record = ExcludedOpportunity(
                title=opp.title,
                sponsor=opp.sponsor,
                source_name=opp.source_name,
                source_url=opp.source_url,
                exclusion_reason=exclusion_reason,  # type: ignore[arg-type]
                exclusion_detail="; ".join(notes) if notes else None,
            )
            logger.info(
                "EXCLUDED '%s': %s",
                opp.title[:60],
                exclusion_reason,
            )

        return opp, excluded_record
