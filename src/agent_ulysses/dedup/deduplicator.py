"""Duplicate detection using fuzzy title matching and URL normalization.

Produces audit records for every dedup decision.
"""

import logging
from typing import Optional
from urllib.parse import urlparse, urlunparse

from rapidfuzz import fuzz

from agent_ulysses.models import ExcludedOpportunity, ExclusionReason, Opportunity

logger = logging.getLogger("agent_ulysses.dedup")


def normalize_url(url: Optional[str]) -> Optional[str]:
    """Normalize a URL for comparison (lowercase, strip trailing slash, remove query params).

    Args:
        url: Raw URL string.

    Returns:
        Normalized URL or None.
    """
    if not url:
        return None
    try:
        parsed = urlparse(url.lower().strip())
        # Reconstruct without query/fragment, strip trailing slash
        normalized = urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path.rstrip("/"),
            "",  # params
            "",  # query
            "",  # fragment
        ))
        return normalized
    except Exception:
        return url.lower().strip()


class Deduplicator:
    """Detects and resolves duplicate opportunities.

    Uses a two-pass strategy:
    1. Exact URL match (after normalization)
    2. Fuzzy title similarity above a configurable threshold

    Args:
        title_similarity_threshold: Minimum fuzzy ratio (0-100) to consider titles duplicates.
        url_normalization: Whether to use URL normalization for dedup.
    """

    def __init__(
        self,
        title_similarity_threshold: int = 85,
        url_normalization: bool = True,
    ):
        self.title_similarity_threshold = title_similarity_threshold
        self.url_normalization = url_normalization

    def deduplicate(
        self,
        opportunities: list[Opportunity],
    ) -> tuple[list[Opportunity], list[ExcludedOpportunity], list[dict]]:
        """Remove duplicates from a list of opportunities.

        Keeps the version with more complete data (higher field count).

        Args:
            opportunities: List of candidate opportunities.

        Returns:
            Tuple of (deduplicated list, excluded duplicates, resolution audit records).
        """
        if not opportunities:
            return [], [], []

        kept: list[Opportunity] = []
        excluded: list[ExcludedOpportunity] = []
        resolutions: list[dict] = []

        # Index for fast lookup
        url_index: dict[str, int] = {}  # normalized_url -> index in kept
        title_index: list[tuple[str, int]] = []  # (title, index in kept)

        for opp in opportunities:
            duplicate_of: Optional[int] = None
            match_type: Optional[str] = None
            match_detail: Optional[str] = None

            # Pass 1: URL match
            if self.url_normalization and opp.source_url:
                norm_url = normalize_url(opp.source_url)
                if norm_url and norm_url in url_index:
                    duplicate_of = url_index[norm_url]
                    match_type = "url_exact"
                    match_detail = f"URL matches kept[{duplicate_of}]"

            # Pass 2: Fuzzy title match (only if URL didn't match)
            if duplicate_of is None and opp.title:
                opp_title_lower = opp.title.lower().strip()
                for existing_title, existing_idx in title_index:
                    ratio = fuzz.ratio(opp_title_lower, existing_title)
                    if ratio >= self.title_similarity_threshold:
                        duplicate_of = existing_idx
                        match_type = "title_fuzzy"
                        match_detail = (
                            f"Title similarity {ratio}% with kept[{existing_idx}]: "
                            f"'{kept[existing_idx].title[:50]}'"
                        )
                        break

            if duplicate_of is not None:
                # Decide which to keep: prefer the one with more complete data
                existing = kept[duplicate_of]
                opp_completeness = _field_completeness(opp)
                existing_completeness = _field_completeness(existing)

                if opp_completeness > existing_completeness:
                    # Replace the existing with this one
                    old = kept[duplicate_of]
                    kept[duplicate_of] = opp
                    # Update indices
                    if self.url_normalization and opp.source_url:
                        norm_url = normalize_url(opp.source_url)
                        if norm_url:
                            url_index[norm_url] = duplicate_of
                    title_index = [
                        (t, i) if i != duplicate_of else (opp.title.lower().strip(), i)
                        for t, i in title_index
                    ]
                    excluded.append(ExcludedOpportunity(
                        title=old.title,
                        sponsor=old.sponsor,
                        source_name=old.source_name,
                        source_url=old.source_url,
                        exclusion_reason=ExclusionReason.DUPLICATE,
                        exclusion_detail=f"Replaced by more complete record from {opp.source_name}",
                    ))
                    resolutions.append({
                        "action": "replaced",
                        "kept": opp.id,
                        "removed": old.id,
                        "match_type": match_type,
                        "match_detail": match_detail,
                    })
                    logger.info(
                        "DEDUP: Replaced '%s' (from %s) with '%s' (from %s) — %s",
                        old.title[:50], old.source_name,
                        opp.title[:50], opp.source_name,
                        match_detail,
                    )
                else:
                    # Keep existing, exclude this one
                    excluded.append(ExcludedOpportunity(
                        title=opp.title,
                        sponsor=opp.sponsor,
                        source_name=opp.source_name,
                        source_url=opp.source_url,
                        exclusion_reason=ExclusionReason.DUPLICATE,
                        exclusion_detail=f"Duplicate of '{existing.title[:50]}' from {existing.source_name}",
                    ))
                    resolutions.append({
                        "action": "excluded",
                        "kept": existing.id,
                        "removed": opp.id,
                        "match_type": match_type,
                        "match_detail": match_detail,
                    })
                    logger.info(
                        "DEDUP: Excluded '%s' (from %s) — duplicate of '%s' — %s",
                        opp.title[:50], opp.source_name,
                        existing.title[:50], match_detail,
                    )
            else:
                # Not a duplicate — add to kept
                idx = len(kept)
                kept.append(opp)

                if self.url_normalization and opp.source_url:
                    norm_url = normalize_url(opp.source_url)
                    if norm_url:
                        url_index[norm_url] = idx

                if opp.title:
                    title_index.append((opp.title.lower().strip(), idx))

        logger.info(
            "Dedup complete: %d input → %d kept, %d excluded",
            len(opportunities), len(kept), len(excluded),
        )
        return kept, excluded, resolutions


def _field_completeness(opp: Opportunity) -> int:
    """Count non-None fields as a proxy for data completeness.

    Args:
        opp: Opportunity to score.

    Returns:
        Number of non-None, non-empty fields.
    """
    score = 0
    check_fields = [
        opp.title, opp.description, opp.sponsor, opp.deadline,
        opp.source_url, opp.award_ceiling, opp.award_floor,
        opp.eligible_applicants, opp.posted_date,
        opp.funding_opportunity_number,
    ]
    for field in check_fields:
        if field is not None:
            if isinstance(field, str) and not field.strip():
                continue
            score += 1
    return score
