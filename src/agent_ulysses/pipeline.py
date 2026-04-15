"""Five-stage pipeline orchestrator for Agent Ulysses.

Stage 1: Broad Collection — search all enabled sources
Stage 2: Filtering — active/open, deadline >= cutoff, relevant, non-duplicate
Stage 3: Validation — verify URLs, deadlines, and status from source pages
Stage 4: Ranking — score and rank by relevance, urgency, and confidence
Stage 5: Reporting — generate PDF, JSON, CSV outputs
"""

import asyncio
import logging
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from agent_ulysses.config import UlyssesConfig
from agent_ulysses.dedup import Deduplicator
from agent_ulysses.fetch import Fetcher
from agent_ulysses.models import (
    ExcludedOpportunity,
    ExclusionReason,
    Opportunity,
    OpportunityStatus,
    PriorityFlag,
    ReportData,
    RunMetadata,
    SourceHealth,
)
from agent_ulysses.query import QueryBuilder
from agent_ulysses.report import export_csv, export_json, render_pdf
from agent_ulysses.score import OpportunityScorer
from agent_ulysses.sources import SOURCE_REGISTRY, get_adapter
from agent_ulysses.validate import OpportunityValidator

logger = logging.getLogger("agent_ulysses.pipeline")


class Pipeline:
    """Main pipeline orchestrator.

    Executes the five-stage search-validate-rank-report workflow.

    Args:
        config: Loaded configuration object.
    """

    def __init__(self, config: UlyssesConfig):
        self.config = config
        self.run_id = f"run_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

        # Build components from config
        fetcher_cfg = config.default.get("fetcher", {})
        self.fetcher = Fetcher(
            user_agent=fetcher_cfg.get("user_agent", "AgentUlysses/0.1"),
            timeout=fetcher_cfg.get("timeout", 30),
            max_retries=fetcher_cfg.get("max_retries", 3),
            retry_backoff=fetcher_cfg.get("retry_backoff", 2.0),
            rate_limit_delay=fetcher_cfg.get("rate_limit_delay", 1.5),
            verify_ssl=fetcher_cfg.get("verify_ssl", True),
        )

        self.query_builder = QueryBuilder(
            keyword_families=config.get_keyword_families(),
            sponsor_vocabulary=config.get_sponsor_vocabulary(),
            profiles=config.get_profiles(),
        )

        deadline_cutoff = date.fromisoformat(config.deadline_cutoff)

        validation_cfg = config.default.get("validation", {})
        self.validator = OpportunityValidator(
            fetcher=self.fetcher,
            deadline_cutoff=deadline_cutoff,
            require_live_url=validation_cfg.get("require_live_url", True),
            require_deadline_or_rolling=validation_cfg.get("require_deadline_or_rolling", True),
            flag_ambiguous_deadlines=validation_cfg.get("flag_ambiguous_deadlines", True),
        )

        dedup_cfg = config.default.get("dedup", {})
        self.deduplicator = Deduplicator(
            title_similarity_threshold=dedup_cfg.get("title_similarity_threshold", 85),
            url_normalization=dedup_cfg.get("url_normalization", True),
        )

        scoring_cfg = config.default.get("scoring", {})
        self.scorer = OpportunityScorer(
            profiles=config.get_profiles(),
            keyword_families=config.get_keyword_families(),
            weights=scoring_cfg,
            deadline_cutoff=deadline_cutoff,
        )

        self.deadline_cutoff = deadline_cutoff

    async def run(self) -> ReportData:
        """Execute the full pipeline.

        Returns:
            Complete report data for all stages.
        """
        run_start = datetime.utcnow()
        logger.info("=" * 70)
        logger.info("AGENT ULYSSES — Run %s", self.run_id)
        logger.info("Deadline cutoff: %s", self.deadline_cutoff)
        logger.info("Dry run: %s", self.config.dry_run)
        logger.info("=" * 70)

        # Initialize tracking
        all_opportunities: list[Opportunity] = []
        all_excluded: list[ExcludedOpportunity] = []
        source_health: list[SourceHealth] = []
        all_keywords_used: list[str] = []

        enabled_sources = self.config.get_enabled_sources()
        logger.info("Enabled sources: %s", list(enabled_sources.keys()))

        # ============================
        # STAGE 1: Broad Collection
        # ============================
        logger.info("--- STAGE 1: Broad Collection ---")
        stage1_start = time.monotonic()

        for source_name, source_cfg in enabled_sources.items():
            adapter_name = source_cfg.get("adapter", source_name)

            try:
                adapter_cls = get_adapter(adapter_name)
            except KeyError as exc:
                logger.error("No adapter for source '%s': %s", source_name, exc)
                source_health.append(SourceHealth(
                    source_name=source_name,
                    display_name=source_cfg.get("display_name", source_name),
                    enabled=True,
                    accessible=False,
                    error_message=f"Adapter not found: {adapter_name}",
                ))
                continue

            adapter = adapter_cls(source_name, source_cfg, self.fetcher)

            # Build keywords for this source
            keywords = self.query_builder.get_families_for_source(source_cfg)
            all_keywords_used.extend(keywords)

            # Search
            search_start = time.monotonic()
            try:
                logger.info("Searching source: %s (%d keywords)", source_name, len(keywords))
                results = await adapter.search(keywords)
                search_elapsed = time.monotonic() - search_start

                logger.info(
                    "Source '%s': %d opportunities found (%.1fs)",
                    source_name,
                    len(results),
                    search_elapsed,
                )

                source_health.append(SourceHealth(
                    source_name=source_name,
                    display_name=adapter.display_name,
                    enabled=True,
                    accessible=True,
                    opportunities_found=len(results),
                    response_time_seconds=round(search_elapsed, 2),
                ))

                all_opportunities.extend(results)

            except Exception as exc:
                search_elapsed = time.monotonic() - search_start
                logger.error(
                    "Source '%s' FAILED after %.1fs: %s: %s",
                    source_name,
                    search_elapsed,
                    type(exc).__name__,
                    exc,
                )
                source_health.append(SourceHealth(
                    source_name=source_name,
                    display_name=adapter.display_name,
                    enabled=True,
                    accessible=False,
                    error_message=f"{type(exc).__name__}: {exc}",
                    response_time_seconds=round(search_elapsed, 2),
                ))

        stage1_elapsed = time.monotonic() - stage1_start
        logger.info(
            "Stage 1 complete: %d total opportunities from %d sources (%.1fs)",
            len(all_opportunities),
            len(enabled_sources),
            stage1_elapsed,
        )

        # ============================
        # STAGE 2: Filtering + Dedup
        # ============================
        logger.info("--- STAGE 2: Filtering & Deduplication ---")

        # Pre-filter: remove obviously expired or irrelevant
        filtered: list[Opportunity] = []
        for opp in all_opportunities:
            # Skip if deadline is clearly past
            if opp.deadline and opp.deadline < self.deadline_cutoff:
                all_excluded.append(ExcludedOpportunity(
                    title=opp.title,
                    sponsor=opp.sponsor,
                    source_name=opp.source_name,
                    source_url=opp.source_url,
                    exclusion_reason=ExclusionReason.EXPIRED,
                    exclusion_detail=f"Deadline {opp.deadline} before cutoff {self.deadline_cutoff}",
                ))
                continue

            # Skip if status is explicitly closed or archived
            if opp.status in (OpportunityStatus.CLOSED, OpportunityStatus.ARCHIVED):
                all_excluded.append(ExcludedOpportunity(
                    title=opp.title,
                    sponsor=opp.sponsor,
                    source_name=opp.source_name,
                    source_url=opp.source_url,
                    exclusion_reason=ExclusionReason.CLOSED
                    if opp.status == OpportunityStatus.CLOSED
                    else ExclusionReason.ARCHIVED,
                ))
                continue

            filtered.append(opp)

        logger.info(
            "Pre-filter: %d → %d (%d excluded)",
            len(all_opportunities),
            len(filtered),
            len(all_opportunities) - len(filtered),
        )

        # Deduplicate
        deduped, dedup_excluded, dedup_resolutions = self.deduplicator.deduplicate(filtered)
        all_excluded.extend(dedup_excluded)

        logger.info(
            "Dedup: %d → %d (%d duplicates removed)",
            len(filtered),
            len(deduped),
            len(dedup_excluded),
        )

        # ============================
        # STAGE 3: Validation
        # ============================
        logger.info("--- STAGE 3: Validation ---")
        validated: list[Opportunity] = []

        # Run validation concurrently with a semaphore to limit parallel requests
        sem = asyncio.Semaphore(5)

        async def _validate_one(opp: Opportunity):
            async with sem:
                return await self.validator.validate(opp)

        tasks = [_validate_one(opp) for opp in deduped]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for i, result in enumerate(results):
            opp = deduped[i]
            if isinstance(result, Exception):
                logger.error(
                    "Validation error for '%s': %s: %s",
                    opp.title[:50],
                    type(result).__name__,
                    result,
                )
                opp.priority_flags.append(PriorityFlag.NEEDS_HUMAN_REVIEW)
                validated.append(opp)
            else:
                validated_opp, excluded_record = result
                if excluded_record:
                    all_excluded.append(excluded_record)
                else:
                    validated.append(validated_opp)

        logger.info(
            "Validation: %d → %d validated (%d excluded)",
            len(deduped),
            len(validated),
            len(deduped) - len(validated),
        )

        # ============================
        # STAGE 4: Ranking
        # ============================
        logger.info("--- STAGE 4: Ranking ---")
        ranked = self.scorer.rank(validated)

        # Apply relevance threshold — exclude very low relevance
        relevance_threshold = 0.05
        final: list[Opportunity] = []
        for opp in ranked:
            if opp.relevance_score < relevance_threshold and not opp.matched_keywords:
                all_excluded.append(ExcludedOpportunity(
                    title=opp.title,
                    sponsor=opp.sponsor,
                    source_name=opp.source_name,
                    source_url=opp.source_url,
                    exclusion_reason=ExclusionReason.IRRELEVANT,
                    exclusion_detail=f"Relevance score {opp.relevance_score:.3f} below threshold",
                ))
            else:
                final.append(opp)

        # Limit to max results
        if len(final) > self.config.max_results:
            logger.info(
                "Trimming results from %d to %d (max_results)",
                len(final),
                self.config.max_results,
            )
            final = final[: self.config.max_results]

        logger.info("Ranking complete: %d final opportunities", len(final))

        # Update source health with after-filter counts
        source_after_filter: dict[str, int] = {}
        for opp in final:
            source_after_filter[opp.source_name] = (
                source_after_filter.get(opp.source_name, 0) + 1
            )
        for sh in source_health:
            sh.opportunities_after_filter = source_after_filter.get(sh.source_name, 0)

        # ============================
        # STAGE 5: Reporting
        # ============================
        logger.info("--- STAGE 5: Reporting ---")

        # Deduplicate keywords list
        unique_keywords = list(dict.fromkeys(all_keywords_used))

        run_metadata = RunMetadata(
            run_id=self.run_id,
            run_start=run_start,
            run_end=datetime.utcnow(),
            deadline_cutoff=self.deadline_cutoff,
            sources_checked=len(enabled_sources),
            sources_accessible=sum(1 for sh in source_health if sh.accessible),
            sources_failed=sum(1 for sh in source_health if not sh.accessible),
            total_opportunities_found=len(all_opportunities),
            total_after_dedup=len(deduped),
            total_validated=len(validated),
            total_included=len(final),
            total_excluded=len(all_excluded),
            dry_run=self.config.dry_run,
            config_snapshot=self.config.to_snapshot(),
            query_keywords_used=unique_keywords[:200],
        )

        report_data = ReportData(
            metadata=run_metadata,
            opportunities=final,
            excluded=all_excluded,
            source_health=source_health,
            duplicate_resolutions=dedup_resolutions,
        )

        if not self.config.dry_run:
            output_dir = Path(self.config.output_dir)
            now = datetime.utcnow()
            filename = self.config.filename_pattern.format(
                date=now.strftime("%Y_%m_%d"),
                time=now.strftime("%H%M%S"),
                timestamp=now.strftime("%Y%m%d_%H%M%S"),
            )
            base_path = output_dir / filename

            try:
                pdf_path = render_pdf(report_data, base_path)
                logger.info("PDF report: %s", pdf_path)
            except Exception as exc:
                logger.error("PDF generation failed: %s: %s", type(exc).__name__, exc)

            try:
                json_path = export_json(report_data, base_path)
                logger.info("JSON report: %s", json_path)
            except Exception as exc:
                logger.error("JSON export failed: %s: %s", type(exc).__name__, exc)

            try:
                opp_csv, exc_csv = export_csv(report_data, base_path)
                logger.info("CSV reports: %s, %s", opp_csv, exc_csv)
            except Exception as exc:
                logger.error("CSV export failed: %s: %s", type(exc).__name__, exc)
        else:
            logger.info("DRY RUN — no output files generated")

        # Close fetcher
        await self.fetcher.close()

        logger.info("=" * 70)
        logger.info("AGENT ULYSSES — Run complete")
        logger.info(
            "Found: %d | Deduped: %d | Validated: %d | Included: %d | Excluded: %d",
            len(all_opportunities),
            len(deduped),
            len(validated),
            len(final),
            len(all_excluded),
        )
        logger.info("=" * 70)

        return report_data
