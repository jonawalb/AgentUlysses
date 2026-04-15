"""JSON export for Agent Ulysses report data.

Produces machine-readable output with all opportunities and metadata.
"""

import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from agent_ulysses.models import ReportData

logger = logging.getLogger("agent_ulysses.report.json")


class _DateEncoder(json.JSONEncoder):
    """JSON encoder that handles date and datetime objects."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, date):
            return obj.isoformat()
        return super().default(obj)


def export_json(report_data: ReportData, output_path: Path) -> Path:
    """Export report data as JSON.

    Args:
        report_data: Complete report data.
        output_path: Target file path (should end in .json).

    Returns:
        Path to the written file.
    """
    output_path = output_path.with_suffix(".json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    data = {
        "metadata": report_data.metadata.model_dump(),
        "opportunities": [opp.model_dump() for opp in report_data.opportunities],
        "excluded": [exc.model_dump() for exc in report_data.excluded],
        "source_health": [sh.model_dump() for sh in report_data.source_health],
        "duplicate_resolutions": report_data.duplicate_resolutions,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, cls=_DateEncoder, indent=2, ensure_ascii=False)

    logger.info("JSON report written: %s (%d opportunities)", output_path, len(report_data.opportunities))
    return output_path
