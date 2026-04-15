#!/usr/bin/env python3
"""Taiwan Security Monitor — focused run.

Searches Grants.gov + manual SAM.gov seed for China/Taiwan/Indo-Pacific
opportunities, scored specifically against the Taiwan Security Monitor profile.
"""

import asyncio
import json
import logging
import sys
from datetime import date
from pathlib import Path

# Ensure the project is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv
load_dotenv()

from agent_ulysses.config import UlyssesConfig
from agent_ulysses.logging_config import setup_logging
from agent_ulysses.pipeline import Pipeline


# Taiwan/China/Indo-Pacific focused keywords
TAIWAN_KEYWORDS = [
    "Taiwan security",
    "cross-strait",
    "Indo-Pacific deterrence",
    "China strategic competition",
    "PRC military",
    "Taiwan Strait",
    "East Asia security",
    "Indo-Pacific defense",
    "China deterrence",
    "Taiwan defense",
    "strategic signaling China",
    "Indo-Pacific allies",
    "maritime security Pacific",
    "China military modernization",
    "asymmetric deterrence Taiwan",
]


def main():
    setup_logging(level="INFO")
    logger = logging.getLogger("taiwan_run")

    logger.info("=== Taiwan Security Monitor — Focused Run ===")

    # Load config with overrides
    config = UlyssesConfig(
        overrides={
            "run": {
                "output_dir": "output/taiwan_monitor",
                "max_results": 100,
                "deadline_cutoff": "2026-01-01",
            },
        }
    )

    # Disable all sources except grants_gov and sam_gov_manual
    all_sources = config.sources.get("sources", {})
    for name in all_sources:
        if name in ("grants_gov", "sam_gov_manual"):
            all_sources[name]["enabled"] = True
        else:
            all_sources[name]["enabled"] = False

    logger.info("Enabled sources: grants_gov, sam_gov_manual")
    logger.info("Keywords: %d Taiwan/China/Indo-Pacific focused terms", len(TAIWAN_KEYWORDS))

    # Override keywords in the pipeline
    pipeline = Pipeline(config)

    # Monkey-patch the query builder to use our focused keywords
    original_build = pipeline.query_builder.get_families_for_source

    def taiwan_build(source_config: dict, max_queries: int = 50) -> list[str]:
        return TAIWAN_KEYWORDS

    pipeline.query_builder.get_families_for_source = taiwan_build

    try:
        report_data = asyncio.run(pipeline.run())
    except KeyboardInterrupt:
        logger.warning("Run interrupted")
        sys.exit(130)
    except Exception as exc:
        logger.error("Pipeline failed: %s: %s", type(exc).__name__, exc, exc_info=True)
        sys.exit(1)

    # Summary
    meta = report_data.metadata
    print("\n" + "=" * 60)
    print("TAIWAN SECURITY MONITOR — Run Complete")
    print("=" * 60)
    print(f"  Run ID:        {meta.run_id}")
    print(f"  Sources:       {meta.sources_checked} checked, {meta.sources_accessible} OK")
    print(f"  Found:         {meta.total_opportunities_found}")
    print(f"  After dedup:   {meta.total_after_dedup}")
    print(f"  Validated:     {meta.total_validated}")
    print(f"  Included:      {meta.total_included}")
    print(f"  Excluded:      {meta.total_excluded}")
    print(f"\n  Output dir:    output/taiwan_monitor")
    print("=" * 60)


if __name__ == "__main__":
    main()
