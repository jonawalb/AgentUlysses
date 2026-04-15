"""CSV export for Agent Ulysses report data.

Produces a flat CSV with one row per opportunity for spreadsheet use.
"""

import csv
import logging
from pathlib import Path

from agent_ulysses.models import ReportData

logger = logging.getLogger("agent_ulysses.report.csv")

# Column definitions for the opportunities CSV
_OPPORTUNITY_COLUMNS = [
    "id",
    "title",
    "sponsor",
    "sub_agency",
    "deadline",
    "deadline_text",
    "status",
    "opportunity_type",
    "award_ceiling",
    "award_floor",
    "estimated_total_funding",
    "eligibility_notes",
    "source_name",
    "source_url",
    "application_url",
    "relevance_score",
    "composite_score",
    "confidence_score",
    "priority_flags",
    "matched_profiles",
    "matched_keywords",
    "relevance_rationale",
    "suggested_mason_fit",
    "recommended_next_step",
    "funding_opportunity_number",
    "date_accessed",
]

_EXCLUDED_COLUMNS = [
    "title",
    "sponsor",
    "source_name",
    "source_url",
    "exclusion_reason",
    "exclusion_detail",
    "date_accessed",
]


def export_csv(report_data: ReportData, output_path: Path) -> tuple[Path, Path]:
    """Export report data as CSV files.

    Produces two files:
    - opportunities CSV with all included opportunities
    - excluded CSV with all exclusion records

    Args:
        report_data: Complete report data.
        output_path: Base path (suffixes will be added).

    Returns:
        Tuple of (opportunities_path, excluded_path).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Opportunities CSV
    opp_path = output_path.with_name(output_path.stem + "_opportunities.csv")
    with open(opp_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=_OPPORTUNITY_COLUMNS, extrasaction="ignore")
        writer.writeheader()

        for opp in report_data.opportunities:
            row = {
                "id": opp.id,
                "title": opp.title,
                "sponsor": opp.sponsor,
                "sub_agency": opp.sub_agency or "",
                "deadline": opp.deadline.isoformat() if opp.deadline else "",
                "deadline_text": opp.deadline_text or "",
                "status": opp.status.value,
                "opportunity_type": opp.opportunity_type.value,
                "award_ceiling": opp.award_ceiling or "",
                "award_floor": opp.award_floor or "",
                "estimated_total_funding": opp.estimated_total_funding or "",
                "eligibility_notes": opp.eligibility_notes or "",
                "source_name": opp.source_name,
                "source_url": opp.source_url or "",
                "application_url": opp.application_url or "",
                "relevance_score": f"{opp.relevance_score:.4f}",
                "composite_score": f"{opp.composite_score:.4f}",
                "confidence_score": f"{opp.confidence_score:.4f}",
                "priority_flags": "; ".join(pf.value for pf in opp.priority_flags),
                "matched_profiles": "; ".join(opp.matched_profiles),
                "matched_keywords": "; ".join(opp.matched_keywords[:10]),
                "relevance_rationale": opp.relevance_rationale or "",
                "suggested_mason_fit": opp.suggested_mason_fit or "",
                "recommended_next_step": opp.recommended_next_step or "",
                "funding_opportunity_number": opp.funding_opportunity_number or "",
                "date_accessed": opp.date_accessed.isoformat(),
            }
            writer.writerow(row)

    logger.info("Opportunities CSV written: %s (%d rows)", opp_path, len(report_data.opportunities))

    # Excluded CSV
    exc_path = output_path.with_name(output_path.stem + "_excluded.csv")
    with open(exc_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=_EXCLUDED_COLUMNS, extrasaction="ignore")
        writer.writeheader()

        for exc in report_data.excluded:
            row = {
                "title": exc.title,
                "sponsor": exc.sponsor or "",
                "source_name": exc.source_name,
                "source_url": exc.source_url or "",
                "exclusion_reason": exc.exclusion_reason.value,
                "exclusion_detail": exc.exclusion_detail or "",
                "date_accessed": exc.date_accessed.isoformat(),
            }
            writer.writerow(row)

    logger.info("Excluded CSV written: %s (%d rows)", exc_path, len(report_data.excluded))

    return opp_path, exc_path
