# Agent Ulysses

**Grant Discovery & Opportunity Intelligence System**
*For George Mason University — Schar School of Policy and Government*

Agent Ulysses is a production-grade automated grant discovery system that searches, validates, ranks, and reports live funding opportunities relevant to George Mason University's national security, defense, technology, intelligence, cyber, AI, and public policy research ecosystem.

---

## Quick Start

```bash
# Install
cd AgentUlysses
uv venv && uv pip install -e ".[dev]"

# Run full search pipeline
agent-ulysses search

# Dry run (search + validate, no output files)
agent-ulysses search --dry-run --log-level DEBUG

# Check source accessibility
agent-ulysses check-sources

# Show resolved config
agent-ulysses show-config
```

## Architecture

```
Pipeline Stages:
  1. Broad Collection → Search all enabled sources (APIs + web scraping)
  2. Filtering        → Remove expired, closed, archived; deduplicate
  3. Validation       → Verify URLs, deadlines, page status
  4. Ranking          → Score by relevance to Mason profiles
  5. Reporting        → Generate PDF, JSON, CSV outputs
```

### Module Structure

```
src/agent_ulysses/
├── cli.py              # Click CLI entry point
├── config.py           # YAML config loader with env var resolution
├── models.py           # Pydantic data models
├── pipeline.py         # 5-stage orchestrator
├── logging_config.py   # Structured logging
├── sources/            # Source adapters (one per data source)
│   ├── base.py         # Abstract adapter interface
│   ├── grants_gov.py   # Grants.gov REST API
│   ├── sam_gov.py      # SAM.gov API (requires API key)
│   ├── nsf.py          # NSF opportunities page
│   ├── challenge_gov.py # Challenge.gov API
│   └── generic_web.py  # Configurable web scraper
├── query/builder.py    # Keyword expansion engine
├── fetch/fetcher.py    # HTTP client (retries, rate limits)
├── validate/validator.py # URL + deadline + status checks
├── dedup/deduplicator.py # Fuzzy + exact dedup
├── score/scorer.py     # Relevance scoring + ranking
└── report/
    ├── pdf_renderer.py # ReportLab PDF
    ├── json_export.py  # JSON output
    └── csv_export.py   # CSV output
```

## Configuration

All configuration is in `config/`:

| File | Purpose |
|------|---------|
| `default.yaml` | Run settings, fetcher, validation, scoring weights |
| `keywords.yaml` | Keyword families and synonyms |
| `sources.yaml` | Source registry (enable/disable, endpoints) |
| `profiles.yaml` | Mason institutional profiles for relevance |

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `ULYSSES_SAM_GOV_API_KEY` | SAM.gov API key (required for SAM.gov) |
| `ULYSSES_GRANTS_GOV_API_KEY` | Grants.gov API key (optional) |

### CLI Options

```bash
agent-ulysses search [OPTIONS]

Options:
  --config-dir PATH     Config directory (default: project config/)
  --output-dir PATH     Output directory override
  --dry-run             Search + validate without generating files
  --deadline-cutoff     Override deadline cutoff (YYYY-MM-DD)
  --max-results INT     Max opportunities in report
  --log-level           DEBUG | INFO | WARNING | ERROR
  --log-file PATH       Also write logs to file
  --sources TEXT         Comma-separated source names to run
```

## Output

Each run produces:

| File | Format | Contents |
|------|--------|----------|
| `AgentUlysses_YYYY_MM_DD_HHMMSS.pdf` | PDF | Executive report with cover, summary, details, appendices |
| `AgentUlysses_YYYY_MM_DD_HHMMSS.json` | JSON | Full machine-readable data |
| `AgentUlysses_*_opportunities.csv` | CSV | One row per included opportunity |
| `AgentUlysses_*_excluded.csv` | CSV | One row per excluded opportunity with reason |

## Source Coverage

### API-based (structured data)
- **Grants.gov** — Federal grants, cooperative agreements
- **SAM.gov** — Contract opportunities, BAAs, RFPs (requires API key)
- **Challenge.gov** — Federal prize competitions

### Web-scraped (configurable)
- **NSF** — Funding opportunities page
- **DARPA** — Via SAM.gov search
- **ONR** — Funding opportunities page
- **DHS S&T** — Funding page
- **Department of State** — DRL and bureau funding
- **NIST** — Grants and funding
- **Carnegie Corporation** — Grants page
- **MacArthur Foundation** — Grants page
- **Smith Richardson Foundation** — Programs page
- **Open Philanthropy** — RFPs page

### Adding New Sources

1. Create a new adapter in `src/agent_ulysses/sources/`
2. Inherit from `BaseSourceAdapter`
3. Register with `@register_source("your_source")`
4. Add configuration to `config/sources.yaml`
5. See `docs/adding_sources.md` for details

## Testing

```bash
# Run all tests
pytest

# With coverage
pytest --cov=agent_ulysses --cov-report=term-missing

# Specific test file
pytest tests/test_scorer.py -v
```

## Known Limitations

1. **SAM.gov requires API key** — Register at https://api.sam.gov/ to enable
2. **Web-scraped sources are fragile** — HTML structure changes may break parsers; the system logs these failures transparently
3. **Dynamic JS pages** — Some sources render content via JavaScript (e.g., SAM.gov search results); these return limited data from HTML scraping
4. **No NLP** — Keyword matching is exact substring; no semantic similarity
5. **Rate limits** — Aggressive crawling may trigger blocks; polite delays are configured but may need tuning
6. **Foundation sources** — Open calls from foundations are inconsistently published; coverage depends on their web presence
7. **Single-threaded sources** — Sources are searched sequentially (async within each source); parallel source searching is a planned enhancement

## Next-Step Improvements

- Add async parallel source searching for faster runs
- Add semantic similarity scoring (embeddings-based)
- Add scheduled runs via cron or GitHub Actions
- Add email/Slack notification on high-priority finds
- Add historical tracking to detect new vs. recurring opportunities
- Add Selenium/Playwright for JS-rendered pages
- Add CFDA/assistance listing cross-reference
- Add SAM.gov entity registration check for Mason
- Add indirect cost rate verification
- Add integration with Mason's Office of Sponsored Programs
