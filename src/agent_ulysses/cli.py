"""CLI entry point for Agent Ulysses.

Provides command-line interface for running the pipeline,
including dry-run mode, config overrides, and output control.
"""

import asyncio
import logging
import sys
from pathlib import Path
from typing import Optional

import click
from dotenv import load_dotenv

# Load .env file from current working directory
load_dotenv()

from agent_ulysses import __version__
from agent_ulysses.config import UlyssesConfig
from agent_ulysses.logging_config import setup_logging
from agent_ulysses.pipeline import Pipeline


@click.group()
@click.version_option(version=__version__, prog_name="Agent Ulysses")
def main():
    """Agent Ulysses — Grant Discovery & Opportunity Intelligence System.

    Searches, validates, ranks, and reports live funding opportunities
    relevant to George Mason University national security research.
    """
    pass


@main.command()
@click.option(
    "--config-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Path to config directory. Default: project config/.",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default=None,
    help="Override output directory.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Search and validate but do not generate output files.",
)
@click.option(
    "--deadline-cutoff",
    type=str,
    default=None,
    help="Override deadline cutoff date (YYYY-MM-DD).",
)
@click.option(
    "--max-results",
    type=int,
    default=None,
    help="Maximum opportunities to include in report.",
)
@click.option(
    "--log-level",
    type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"], case_sensitive=False),
    default="INFO",
    help="Log verbosity level.",
)
@click.option(
    "--log-file",
    type=click.Path(path_type=Path),
    default=None,
    help="Write logs to file in addition to stdout.",
)
@click.option(
    "--sources",
    type=str,
    default=None,
    help="Comma-separated list of source names to run (default: all enabled).",
)
def search(
    config_dir: Optional[Path],
    output_dir: Optional[Path],
    dry_run: bool,
    deadline_cutoff: Optional[str],
    max_results: Optional[int],
    log_level: str,
    log_file: Optional[Path],
    sources: Optional[str],
):
    """Run the full Agent Ulysses search pipeline.

    Searches all enabled sources, validates opportunities, ranks by
    relevance to George Mason, and generates PDF/JSON/CSV reports.

    Example:
        agent-ulysses search --dry-run --log-level DEBUG
        agent-ulysses search --output-dir ./reports --deadline-cutoff 2026-06-01
        agent-ulysses search --sources grants_gov,sam_gov
    """
    # Setup logging
    setup_logging(
        level=log_level,
        log_file=str(log_file) if log_file else None,
    )
    logger = logging.getLogger("agent_ulysses.cli")

    logger.info("Agent Ulysses v%s starting", __version__)

    # Build config overrides from CLI args
    overrides: dict = {}
    if output_dir:
        overrides.setdefault("run", {})["output_dir"] = str(output_dir)
    if dry_run:
        overrides.setdefault("run", {})["dry_run"] = True
    if deadline_cutoff:
        overrides.setdefault("run", {})["deadline_cutoff"] = deadline_cutoff
    if max_results:
        overrides.setdefault("run", {})["max_results"] = max_results

    # Load configuration
    try:
        config = UlyssesConfig(
            config_dir=config_dir,
            overrides=overrides if overrides else None,
        )
    except FileNotFoundError as exc:
        logger.error("Configuration error: %s", exc)
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)

    # If specific sources requested, disable others
    if sources:
        requested = {s.strip() for s in sources.split(",")}
        all_sources = config.sources.get("sources", {})
        for name in all_sources:
            if name not in requested:
                all_sources[name]["enabled"] = False
        logger.info("Running only sources: %s", requested)

    # Run the pipeline
    pipeline = Pipeline(config)
    try:
        report_data = asyncio.run(pipeline.run())
    except KeyboardInterrupt:
        logger.warning("Run interrupted by user")
        sys.exit(130)
    except Exception as exc:
        logger.error("Pipeline failed: %s: %s", type(exc).__name__, exc, exc_info=True)
        click.echo(f"Pipeline failed: {exc}", err=True)
        sys.exit(1)

    # Summary output
    meta = report_data.metadata
    click.echo("\n" + "=" * 60)
    click.echo("AGENT ULYSSES — Run Complete")
    click.echo("=" * 60)
    click.echo(f"  Run ID:        {meta.run_id}")
    click.echo(f"  Sources:       {meta.sources_checked} checked, {meta.sources_accessible} OK, {meta.sources_failed} failed")
    click.echo(f"  Found:         {meta.total_opportunities_found}")
    click.echo(f"  After dedup:   {meta.total_after_dedup}")
    click.echo(f"  Validated:     {meta.total_validated}")
    click.echo(f"  Included:      {meta.total_included}")
    click.echo(f"  Excluded:      {meta.total_excluded}")

    if not config.dry_run:
        click.echo(f"\n  Output dir:    {config.output_dir}")
    else:
        click.echo("\n  [DRY RUN — no files written]")

    click.echo("=" * 60)


@main.command()
@click.option(
    "--config-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Path to config directory.",
)
def check_sources(config_dir: Optional[Path]):
    """Check accessibility of all configured sources.

    Performs a health check (HTTP HEAD) on each enabled source
    and reports the results.
    """
    setup_logging(level="INFO")
    logger = logging.getLogger("agent_ulysses.cli")

    try:
        config = UlyssesConfig(config_dir=config_dir)
    except FileNotFoundError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)

    from agent_ulysses.sources import get_adapter

    fetcher_cfg = config.default.get("fetcher", {})
    from agent_ulysses.fetch import Fetcher

    fetcher = Fetcher(
        user_agent=fetcher_cfg.get("user_agent", "AgentUlysses/0.1"),
        timeout=fetcher_cfg.get("timeout", 30),
    )

    async def _check():
        results = []
        for name, cfg in config.get_enabled_sources().items():
            adapter_name = cfg.get("adapter", name)
            try:
                adapter_cls = get_adapter(adapter_name)
                adapter = adapter_cls(name, cfg, fetcher)
                health = await adapter.health_check()
                results.append(health)
            except KeyError:
                click.echo(f"  SKIP  {name} — adapter '{adapter_name}' not found")
                continue

        await fetcher.close()
        return results

    results = asyncio.run(_check())

    click.echo("\nSource Health Check:")
    click.echo("-" * 60)
    for r in results:
        status = "OK" if r.accessible else "FAIL"
        time_str = f"{r.response_time_seconds:.1f}s" if r.response_time_seconds else "N/A"
        error = f" — {r.error_message}" if r.error_message else ""
        click.echo(f"  [{status:4s}] {r.display_name:<35s} ({time_str}){error}")
    click.echo("-" * 60)

    ok = sum(1 for r in results if r.accessible)
    fail = sum(1 for r in results if not r.accessible)
    click.echo(f"  Total: {len(results)} | OK: {ok} | Failed: {fail}")


@main.command()
@click.option(
    "--config-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Path to config directory.",
)
def show_config(config_dir: Optional[Path]):
    """Display the resolved configuration (with API keys redacted)."""
    import json

    setup_logging(level="WARNING")

    try:
        config = UlyssesConfig(config_dir=config_dir)
    except FileNotFoundError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)

    snapshot = config.to_snapshot()
    click.echo(json.dumps(snapshot, indent=2, default=str))


if __name__ == "__main__":
    main()
