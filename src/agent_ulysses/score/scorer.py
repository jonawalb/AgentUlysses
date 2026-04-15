"""Relevance scorer and ranker for opportunities against Mason profiles.

Produces relevance scores, profile matches, rationales, and priority flags.
All scoring logic is transparent and auditable.
"""

import logging
import math
from datetime import date
from typing import Optional

from agent_ulysses.models import (
    Opportunity,
    OpportunityStatus,
    PriorityFlag,
)

logger = logging.getLogger("agent_ulysses.score")

# Sponsor prestige tiers (configurable via expansion)
_SPONSOR_PRESTIGE: dict[str, float] = {
    # Tier 1: Major federal agencies
    "darpa": 1.0,
    "dod": 0.95,
    "nsf": 0.95,
    "onr": 0.90,
    "arpa-h": 0.90,
    "afrl": 0.88,
    "army research office": 0.88,
    "aro": 0.88,
    "dhs": 0.85,
    "department of state": 0.85,
    "dos": 0.85,
    "nih": 0.85,
    "doe": 0.85,
    "nist": 0.85,
    "nasa": 0.85,
    "odni": 0.90,
    "iarpa": 0.92,
    "cisa": 0.82,
    # Tier 2: Foundations
    "carnegie corporation": 0.80,
    "macarthur foundation": 0.78,
    "smith richardson": 0.78,
    "open philanthropy": 0.75,
    # Tier 3: Other
    "doj": 0.70,
    "usaid": 0.70,
    "commerce": 0.70,
}


class OpportunityScorer:
    """Scores and ranks opportunities for Mason relevance.

    Args:
        profiles: Mason institutional profiles from config.
        keyword_families: Keyword families for matching.
        weights: Scoring weight configuration dict.
        deadline_cutoff: For time sensitivity calculation.
    """

    def __init__(
        self,
        profiles: dict,
        keyword_families: dict,
        weights: Optional[dict] = None,
        deadline_cutoff: Optional[date] = None,
    ):
        self.profiles = profiles
        self.keyword_families = keyword_families
        self.deadline_cutoff = deadline_cutoff or date.today()

        # Default weights
        w = weights or {}
        self.w_relevance = w.get("relevance_weight", 0.35)
        self.w_time = w.get("time_sensitivity_weight", 0.15)
        self.w_award = w.get("award_size_weight", 0.10)
        self.w_prestige = w.get("sponsor_prestige_weight", 0.15)
        self.w_feasibility = w.get("feasibility_weight", 0.15)
        self.w_confidence = w.get("confidence_weight", 0.10)

        # Build keyword index: keyword_lower -> set of family names
        self._kw_to_families: dict[str, set[str]] = {}
        for family_name, family_data in self.keyword_families.items():
            for kw in family_data.get("primary", []) + family_data.get("synonyms", []):
                self._kw_to_families.setdefault(kw.lower(), set()).add(family_name)

        # Build profile keyword sets
        self._profile_keywords: dict[str, set[str]] = {}
        self._profile_families: dict[str, set[str]] = {}
        for pname, pdata in self.profiles.items():
            kws = {k.lower() for k in pdata.get("keywords", [])}
            fams = set(pdata.get("keyword_families", []))
            # Expand family keywords into profile keywords
            for fam in fams:
                fam_data = self.keyword_families.get(fam, {})
                for kw in fam_data.get("primary", []):
                    kws.add(kw.lower())
            self._profile_keywords[pname] = kws
            self._profile_families[pname] = fams

    def score(self, opp: Opportunity) -> Opportunity:
        """Score a single opportunity and populate relevance fields.

        Args:
            opp: Opportunity to score.

        Returns:
            The same opportunity with scoring fields populated.
        """
        # --- Build searchable text for matching ---
        text_parts = [
            opp.title or "",
            opp.description or "",
            opp.sponsor or "",
            " ".join(opp.keywords_from_source),
        ]
        search_text = " ".join(text_parts).lower()

        # --- 1. Relevance score (keyword + profile matching) ---
        matched_keywords: set[str] = set()
        matched_families: set[str] = set()
        matched_profiles: list[str] = []
        profile_scores: dict[str, float] = {}

        for kw, families in self._kw_to_families.items():
            if kw in search_text:
                matched_keywords.add(kw)
                matched_families.update(families)

        for pname, pkeywords in self._profile_keywords.items():
            matches = pkeywords.intersection(matched_keywords)
            if matches:
                score = len(matches) / max(len(pkeywords), 1)
                profile_scores[pname] = score
                if score > 0.15:  # Minimum threshold to count as a match
                    matched_profiles.append(pname)

        # Relevance is best profile match score, normalized
        relevance_score = max(profile_scores.values()) if profile_scores else 0.0
        relevance_score = min(relevance_score, 1.0)

        # --- 2. Time sensitivity ---
        time_score = 0.5  # Default for unknown/rolling
        if opp.deadline:
            days_until = (opp.deadline - date.today()).days
            if days_until <= 14:
                time_score = 1.0
            elif days_until <= 30:
                time_score = 0.9
            elif days_until <= 60:
                time_score = 0.75
            elif days_until <= 90:
                time_score = 0.6
            else:
                time_score = 0.4

        # --- 3. Award size score ---
        award_score = 0.3  # Default when unknown
        ceiling = opp.award_ceiling or opp.estimated_total_funding
        if ceiling:
            if ceiling >= 5_000_000:
                award_score = 1.0
            elif ceiling >= 1_000_000:
                award_score = 0.85
            elif ceiling >= 500_000:
                award_score = 0.7
            elif ceiling >= 100_000:
                award_score = 0.5
            else:
                award_score = 0.3

        # --- 4. Sponsor prestige ---
        prestige_score = 0.5  # Default
        sponsor_lower = (opp.sponsor or "").lower()
        for sponsor_key, prestige in _SPONSOR_PRESTIGE.items():
            if sponsor_key in sponsor_lower:
                prestige_score = prestige
                break

        # --- 5. Feasibility ---
        feasibility_score = 0.6  # Default
        if opp.eligible_applicants:
            elig_lower = opp.eligible_applicants.lower()
            if any(term in elig_lower for term in [
                "higher education", "university", "academic",
                "nonprofit", "non-profit", "unrestricted",
            ]):
                feasibility_score = 0.9
            elif "state" in elig_lower or "government" in elig_lower:
                feasibility_score = 0.5
            elif "small business" in elig_lower:
                feasibility_score = 0.3

        # --- 6. Confidence score ---
        confidence = self._compute_confidence(opp)

        # --- Composite score ---
        composite = (
            self.w_relevance * relevance_score
            + self.w_time * time_score
            + self.w_award * award_score
            + self.w_prestige * prestige_score
            + self.w_feasibility * feasibility_score
            + self.w_confidence * confidence
        )

        # --- Build rationale ---
        rationale_parts = []
        if matched_profiles:
            best_profile = max(matched_profiles, key=lambda p: profile_scores.get(p, 0))
            profile_data = self.profiles.get(best_profile, {})
            template = profile_data.get("relevance_template", "Relevant to {matched_themes}.")
            theme_str = ", ".join(sorted(matched_families)[:5]).replace("_", " ")
            rationale_parts.append(template.format(matched_themes=theme_str).strip())

        if not rationale_parts:
            if matched_keywords:
                rationale_parts.append(
                    f"Keyword overlap: {', '.join(sorted(matched_keywords)[:5])}."
                )
            else:
                rationale_parts.append("Low keyword overlap with Mason profiles.")

        # --- Suggested fit ---
        if matched_profiles:
            fit_parts = []
            for pname in matched_profiles[:3]:
                pdata = self.profiles.get(pname, {})
                fit_parts.append(pdata.get("display_name", pname))
            suggested_fit = "; ".join(fit_parts)
        else:
            suggested_fit = "General Schar School faculty or cross-center team"

        # --- Priority flags ---
        priority_flags = list(opp.priority_flags)  # preserve existing flags
        if composite >= 0.7 and relevance_score >= 0.5:
            priority_flags.append(PriorityFlag.HIGH_PRIORITY)
        elif composite >= 0.5 and relevance_score >= 0.3:
            priority_flags.append(PriorityFlag.STRONG_FIT)
        elif composite >= 0.3:
            priority_flags.append(PriorityFlag.WORTH_MONITORING)

        if opp.eligible_applicants and feasibility_score < 0.5:
            priority_flags.append(PriorityFlag.REQUIRES_ELIGIBILITY_CHECK)

        # --- Recommended next step ---
        if composite >= 0.7:
            next_step = "Review immediately — strong fit for Mason. Identify PI and begin application."
        elif composite >= 0.5:
            next_step = "Circulate to relevant center directors for interest check."
        elif composite >= 0.3:
            next_step = "Add to watch list; revisit if scope aligns with upcoming proposals."
        else:
            next_step = "Low priority. Monitor for future related opportunities."

        # --- Populate opportunity ---
        opp.relevance_score = round(relevance_score, 4)
        opp.relevance_rationale = " ".join(rationale_parts)
        opp.matched_profiles = matched_profiles
        opp.matched_keywords = sorted(matched_keywords)[:20]
        opp.suggested_mason_fit = suggested_fit
        opp.confidence_score = round(confidence, 4)
        opp.composite_score = round(composite, 4)
        opp.priority_flags = list(set(priority_flags))  # deduplicate
        opp.recommended_next_step = next_step

        return opp

    def rank(self, opportunities: list[Opportunity]) -> list[Opportunity]:
        """Score and rank a list of opportunities by composite score.

        Args:
            opportunities: List of opportunities to rank.

        Returns:
            Sorted list (highest composite first).
        """
        scored = [self.score(opp) for opp in opportunities]
        scored.sort(key=lambda o: o.composite_score, reverse=True)
        logger.info(
            "Ranked %d opportunities. Top: '%s' (%.3f), Bottom: '%s' (%.3f)",
            len(scored),
            scored[0].title[:50] if scored else "N/A",
            scored[0].composite_score if scored else 0,
            scored[-1].title[:50] if scored else "N/A",
            scored[-1].composite_score if scored else 0,
        )
        return scored

    def _compute_confidence(self, opp: Opportunity) -> float:
        """Compute data confidence score based on field completeness and verification.

        Args:
            opp: Opportunity to assess.

        Returns:
            Confidence score between 0.0 and 1.0.
        """
        score = 0.0
        checks = 0

        # Has title
        checks += 1
        if opp.title:
            score += 1.0

        # Has sponsor
        checks += 1
        if opp.sponsor:
            score += 1.0

        # Has deadline or rolling status
        checks += 1
        if opp.deadline or opp.status == OpportunityStatus.ROLLING:
            score += 1.0

        # Has source URL
        checks += 1
        if opp.source_url:
            score += 1.0

        # URL was validated
        checks += 1
        if opp.validation and opp.validation.url_accessible:
            score += 1.0

        # Has description
        checks += 1
        if opp.description and len(opp.description) > 20:
            score += 1.0

        # Has award info
        checks += 1
        if opp.award_ceiling or opp.estimated_total_funding:
            score += 1.0

        # Has eligibility info
        checks += 1
        if opp.eligible_applicants:
            score += 1.0

        return score / max(checks, 1)
