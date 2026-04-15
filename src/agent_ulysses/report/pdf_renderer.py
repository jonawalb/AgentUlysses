"""PDF report renderer using ReportLab.

Produces a polished, executive-facing PDF report with cover page,
executive summary, opportunity details, and appendices.
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from agent_ulysses.models import (
    Opportunity,
    PriorityFlag,
    ReportData,
)

logger = logging.getLogger("agent_ulysses.report.pdf")

# Color scheme
_NAVY = colors.HexColor("#1B365D")
_GOLD = colors.HexColor("#C69214")
_LIGHT_GRAY = colors.HexColor("#F5F5F5")
_DARK_GRAY = colors.HexColor("#333333")
_GREEN = colors.HexColor("#2E7D32")
_RED = colors.HexColor("#C62828")
_AMBER = colors.HexColor("#F57F17")


def _build_styles() -> dict:
    """Build the stylesheet for the PDF."""
    base = getSampleStyleSheet()
    styles = {}

    styles["title"] = ParagraphStyle(
        "UlyssesTitle",
        parent=base["Title"],
        fontSize=28,
        textColor=_NAVY,
        spaceAfter=12,
        alignment=TA_CENTER,
    )
    styles["subtitle"] = ParagraphStyle(
        "UlyssesSubtitle",
        parent=base["Normal"],
        fontSize=14,
        textColor=_GOLD,
        spaceAfter=6,
        alignment=TA_CENTER,
    )
    styles["heading1"] = ParagraphStyle(
        "UlyssesH1",
        parent=base["Heading1"],
        fontSize=18,
        textColor=_NAVY,
        spaceBefore=18,
        spaceAfter=10,
        borderWidth=1,
        borderColor=_NAVY,
        borderPadding=4,
    )
    styles["heading2"] = ParagraphStyle(
        "UlyssesH2",
        parent=base["Heading2"],
        fontSize=14,
        textColor=_NAVY,
        spaceBefore=12,
        spaceAfter=6,
    )
    styles["heading3"] = ParagraphStyle(
        "UlyssesH3",
        parent=base["Heading3"],
        fontSize=11,
        textColor=_DARK_GRAY,
        spaceBefore=8,
        spaceAfter=4,
    )
    styles["body"] = ParagraphStyle(
        "UlyssesBody",
        parent=base["Normal"],
        fontSize=9,
        textColor=_DARK_GRAY,
        spaceBefore=2,
        spaceAfter=4,
        leading=12,
    )
    styles["body_small"] = ParagraphStyle(
        "UlyssesBodySmall",
        parent=base["Normal"],
        fontSize=8,
        textColor=_DARK_GRAY,
        spaceBefore=1,
        spaceAfter=2,
        leading=10,
    )
    styles["label"] = ParagraphStyle(
        "UlyssesLabel",
        parent=base["Normal"],
        fontSize=8,
        textColor=_NAVY,
        spaceBefore=1,
        spaceAfter=1,
        fontName="Helvetica-Bold",
    )
    styles["priority_high"] = ParagraphStyle(
        "PriorityHigh",
        parent=base["Normal"],
        fontSize=9,
        textColor=_RED,
        fontName="Helvetica-Bold",
    )
    styles["priority_strong"] = ParagraphStyle(
        "PriorityStrong",
        parent=base["Normal"],
        fontSize=9,
        textColor=_GREEN,
        fontName="Helvetica-Bold",
    )
    styles["priority_monitor"] = ParagraphStyle(
        "PriorityMonitor",
        parent=base["Normal"],
        fontSize=9,
        textColor=_AMBER,
        fontName="Helvetica-Bold",
    )
    return styles


def _add_page_number(canvas, doc):
    """Add page number footer to each page."""
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(_DARK_GRAY)
    page_num = canvas.getPageNumber()
    canvas.drawRightString(
        letter[0] - 0.75 * inch,
        0.5 * inch,
        f"Agent Ulysses Report — Page {page_num}",
    )
    canvas.restoreState()


def render_pdf(report_data: ReportData, output_path: Path) -> Path:
    """Render the full Agent Ulysses PDF report.

    Args:
        report_data: Complete report data.
        output_path: Target file path.

    Returns:
        Path to the written PDF.
    """
    output_path = output_path.with_suffix(".pdf")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    styles = _build_styles()
    story: list = []

    # --- Cover Page ---
    story.extend(_build_cover_page(report_data, styles))
    story.append(PageBreak())

    # --- Executive Summary ---
    story.extend(_build_executive_summary(report_data, styles))
    story.append(PageBreak())

    # --- Opportunity Details ---
    story.extend(_build_opportunity_sections(report_data, styles))

    # --- Appendices ---
    story.append(PageBreak())
    story.extend(_build_appendices(report_data, styles))

    # Build PDF
    doc = BaseDocTemplate(
        str(output_path),
        pagesize=letter,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
    )

    frame = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        doc.width,
        doc.height,
        id="main",
    )
    doc.addPageTemplates([
        PageTemplate(id="main", frames=[frame], onPage=_add_page_number),
    ])

    doc.build(story)
    logger.info("PDF report written: %s", output_path)
    return output_path


def _build_cover_page(data: ReportData, styles: dict) -> list:
    """Build the cover page elements."""
    elements = []
    elements.append(Spacer(1, 2 * inch))
    elements.append(Paragraph("AGENT ULYSSES", styles["title"]))
    elements.append(Spacer(1, 0.2 * inch))
    elements.append(Paragraph(
        "Grant Discovery &amp; Opportunity Intelligence Report",
        styles["subtitle"],
    ))
    elements.append(Spacer(1, 0.3 * inch))
    elements.append(Paragraph(
        "George Mason University — Schar School of Policy and Government",
        styles["subtitle"],
    ))
    elements.append(Spacer(1, 0.5 * inch))

    # Run metadata
    meta = data.metadata
    meta_lines = [
        f"<b>Run Date:</b> {meta.run_start.strftime('%B %d, %Y at %H:%M UTC')}",
        f"<b>Deadline Cutoff:</b> {meta.deadline_cutoff.isoformat()}",
        f"<b>Sources Checked:</b> {meta.sources_checked} ({meta.sources_accessible} accessible, {meta.sources_failed} failed)",
        f"<b>Opportunities Found:</b> {meta.total_opportunities_found}",
        f"<b>After Deduplication:</b> {meta.total_after_dedup}",
        f"<b>Validated &amp; Included:</b> {meta.total_included}",
        f"<b>Excluded:</b> {meta.total_excluded}",
    ]
    if meta.dry_run:
        meta_lines.insert(0, "<b>MODE: DRY RUN</b>")

    for line in meta_lines:
        elements.append(Paragraph(line, styles["body"]))

    return elements


def _build_executive_summary(data: ReportData, styles: dict) -> list:
    """Build the executive summary section."""
    elements = []
    elements.append(Paragraph("Executive Summary", styles["heading1"]))

    opps = data.opportunities
    if not opps:
        elements.append(Paragraph(
            "No opportunities met all validation criteria for this run.",
            styles["body"],
        ))
        return elements

    # Totals
    elements.append(Paragraph(
        f"<b>{len(opps)}</b> verified, relevant funding opportunities identified.",
        styles["body"],
    ))

    # Top sponsors
    sponsor_counts: dict[str, int] = {}
    for o in opps:
        sponsor_counts[o.sponsor] = sponsor_counts.get(o.sponsor, 0) + 1
    top_sponsors = sorted(sponsor_counts.items(), key=lambda x: x[1], reverse=True)[:8]

    elements.append(Paragraph("Top Sponsor Categories", styles["heading2"]))
    for sponsor, count in top_sponsors:
        elements.append(Paragraph(f"• {sponsor}: {count} opportunities", styles["body"]))

    # Priority breakdown
    high = [o for o in opps if PriorityFlag.HIGH_PRIORITY in o.priority_flags]
    strong = [o for o in opps if PriorityFlag.STRONG_FIT in o.priority_flags]
    monitor = [o for o in opps if PriorityFlag.WORTH_MONITORING in o.priority_flags]

    elements.append(Paragraph("Priority Breakdown", styles["heading2"]))
    elements.append(Paragraph(f"• High Priority: {len(high)}", styles["body"]))
    elements.append(Paragraph(f"• Strong Fit: {len(strong)}", styles["body"]))
    elements.append(Paragraph(f"• Worth Monitoring: {len(monitor)}", styles["body"]))

    # Top priority opportunities
    if high:
        elements.append(Paragraph("Top Priority Opportunities", styles["heading2"]))
        for opp in high[:10]:
            deadline_str = opp.deadline.isoformat() if opp.deadline else "Rolling/TBD"
            elements.append(Paragraph(
                f"<b>{_safe(opp.title[:100])}</b> — {_safe(opp.sponsor)} — Due: {deadline_str}",
                styles["body"],
            ))
            if opp.relevance_rationale:
                elements.append(Paragraph(
                    f"&nbsp;&nbsp;&nbsp;{_safe(opp.relevance_rationale[:200])}",
                    styles["body_small"],
                ))

    # Source health summary
    failed = [sh for sh in data.source_health if not sh.accessible]
    if failed:
        elements.append(Paragraph("Source Outages", styles["heading2"]))
        for sh in failed:
            elements.append(Paragraph(
                f"• {sh.display_name}: {sh.error_message or 'inaccessible'}",
                styles["body"],
            ))

    return elements


def _build_opportunity_sections(data: ReportData, styles: dict) -> list:
    """Build detailed opportunity listings grouped by priority."""
    elements = []
    elements.append(Paragraph("Detailed Opportunity Listings", styles["heading1"]))

    if not data.opportunities:
        elements.append(Paragraph("No opportunities to display.", styles["body"]))
        return elements

    # Group by priority
    groups = [
        ("High Priority", PriorityFlag.HIGH_PRIORITY, styles["priority_high"]),
        ("Strong Fit", PriorityFlag.STRONG_FIT, styles["priority_strong"]),
        ("Worth Monitoring", PriorityFlag.WORTH_MONITORING, styles["priority_monitor"]),
    ]

    categorized: set[str] = set()

    for group_name, flag, priority_style in groups:
        group_opps = [
            o for o in data.opportunities
            if flag in o.priority_flags and o.id not in categorized
        ]
        if not group_opps:
            continue

        elements.append(Paragraph(f"{group_name} ({len(group_opps)})", styles["heading2"]))

        for opp in group_opps:
            categorized.add(opp.id)
            elements.extend(_render_opportunity(opp, styles, priority_style))
            elements.append(Spacer(1, 8))

    # Uncategorized
    remaining = [o for o in data.opportunities if o.id not in categorized]
    if remaining:
        elements.append(Paragraph(f"Other Opportunities ({len(remaining)})", styles["heading2"]))
        for opp in remaining:
            elements.extend(_render_opportunity(opp, styles, styles["body"]))
            elements.append(Spacer(1, 8))

    return elements


def _render_opportunity(opp: Opportunity, styles: dict, priority_style) -> list:
    """Render a single opportunity's details."""
    elements = []

    # Title with priority tag
    flags_str = ", ".join(pf.value for pf in opp.priority_flags) if opp.priority_flags else ""
    title_text = f"<b>{_safe(opp.title[:150])}</b>"
    if flags_str:
        title_text += f" [{_safe(flags_str)}]"
    elements.append(Paragraph(title_text, priority_style))

    # Key metadata table
    rows = []
    if opp.sponsor:
        rows.append(["Sponsor:", _safe(opp.sponsor)])
    if opp.deadline:
        rows.append(["Deadline:", opp.deadline.isoformat()])
    elif opp.deadline_text:
        rows.append(["Deadline:", _safe(opp.deadline_text)])
    rows.append(["Status:", opp.status.value])
    rows.append(["Type:", opp.opportunity_type.value])

    if opp.award_ceiling:
        rows.append(["Award Ceiling:", f"${opp.award_ceiling:,.0f}"])
    if opp.award_floor:
        rows.append(["Award Floor:", f"${opp.award_floor:,.0f}"])
    if opp.estimated_total_funding:
        rows.append(["Est. Total Funding:", f"${opp.estimated_total_funding:,.0f}"])
    if opp.indirect_cost_notes:
        rows.append(["Indirect Costs:", _safe(opp.indirect_cost_notes)])
    if opp.eligible_applicants:
        rows.append(["Eligibility:", _safe(opp.eligible_applicants[:100])])

    rows.append(["Relevance Score:", f"{opp.relevance_score:.2f}"])
    rows.append(["Confidence:", f"{opp.confidence_score:.2f}"])
    rows.append(["Composite Score:", f"{opp.composite_score:.2f}"])

    if opp.source_url:
        # Truncate long URLs for display
        display_url = opp.source_url[:80] + "..." if len(opp.source_url) > 80 else opp.source_url
        rows.append(["Source URL:", _safe(display_url)])

    rows.append(["Source:", opp.source_display_name or opp.source_name])

    if rows:
        table = Table(rows, colWidths=[1.5 * inch, 5.0 * inch])
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("TEXTCOLOR", (0, 0), (0, -1), _NAVY),
            ("TEXTCOLOR", (1, 0), (1, -1), _DARK_GRAY),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("BACKGROUND", (0, 0), (-1, -1), _LIGHT_GRAY),
        ]))
        elements.append(table)

    # Relevance rationale
    if opp.relevance_rationale:
        elements.append(Paragraph(
            f"<b>Mason Fit:</b> {_safe(opp.relevance_rationale[:300])}",
            styles["body_small"],
        ))

    if opp.suggested_mason_fit:
        elements.append(Paragraph(
            f"<b>Suggested Unit:</b> {_safe(opp.suggested_mason_fit)}",
            styles["body_small"],
        ))

    if opp.recommended_next_step:
        elements.append(Paragraph(
            f"<b>Next Step:</b> {_safe(opp.recommended_next_step)}",
            styles["body_small"],
        ))

    if opp.matched_keywords:
        elements.append(Paragraph(
            f"<b>Keywords:</b> {_safe(', '.join(opp.matched_keywords[:10]))}",
            styles["body_small"],
        ))

    return elements


def _build_appendices(data: ReportData, styles: dict) -> list:
    """Build appendix sections."""
    elements = []
    elements.append(Paragraph("Appendices", styles["heading1"]))

    # A: Excluded opportunities
    elements.append(Paragraph("A. Excluded Opportunities", styles["heading2"]))
    if data.excluded:
        for exc in data.excluded[:50]:  # Limit to avoid massive appendix
            elements.append(Paragraph(
                f"• <b>{_safe(exc.title[:80])}</b> ({exc.source_name}) — "
                f"{exc.exclusion_reason.value}"
                + (f": {_safe(exc.exclusion_detail[:100])}" if exc.exclusion_detail else ""),
                styles["body_small"],
            ))
    else:
        elements.append(Paragraph("No opportunities were excluded.", styles["body"]))

    # B: Sources searched
    elements.append(Paragraph("B. Sources Searched", styles["heading2"]))
    for sh in data.source_health:
        status = "OK" if sh.accessible else "FAILED"
        time_str = f"{sh.response_time_seconds:.1f}s" if sh.response_time_seconds else "N/A"
        elements.append(Paragraph(
            f"• {sh.display_name} [{status}] — "
            f"{sh.opportunities_found} found, {sh.opportunities_after_filter} after filter "
            f"({time_str})"
            + (f" — Error: {_safe(sh.error_message[:80])}" if sh.error_message else ""),
            styles["body_small"],
        ))

    # C: Keywords used
    elements.append(Paragraph("C. Query Keywords Used", styles["heading2"]))
    if data.metadata.query_keywords_used:
        kw_text = ", ".join(data.metadata.query_keywords_used[:100])
        elements.append(Paragraph(_safe(kw_text), styles["body_small"]))
    else:
        elements.append(Paragraph("No keywords recorded.", styles["body"]))

    # D: Duplicate resolutions
    if data.duplicate_resolutions:
        elements.append(Paragraph("D. Duplicate Resolutions", styles["heading2"]))
        for res in data.duplicate_resolutions[:30]:
            elements.append(Paragraph(
                f"• {res.get('action', 'unknown')}: kept={res.get('kept', 'N/A')}, "
                f"removed={res.get('removed', 'N/A')} — {_safe(res.get('match_detail', '')[:100])}",
                styles["body_small"],
            ))

    # E: Methodology
    elements.append(Paragraph("E. Validation Methodology", styles["heading2"]))
    elements.append(Paragraph(
        "Each opportunity was validated through the following checks: "
        "(1) URL accessibility via HTTP HEAD request; "
        "(2) Page content scan for closed/archived indicators; "
        "(3) Deadline parsing and future-date verification against configured cutoff; "
        "(4) Status field verification; "
        "(5) Duplicate detection via URL normalization and fuzzy title matching; "
        "(6) Relevance scoring against George Mason institutional profiles. "
        "Opportunities failing any critical check were excluded with documented reasons.",
        styles["body_small"],
    ))

    return elements


def _safe(text: str) -> str:
    """Escape XML-sensitive characters for ReportLab Paragraph.

    Args:
        text: Raw text.

    Returns:
        Escaped text safe for ReportLab XML parsing.
    """
    if not text:
        return ""
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
