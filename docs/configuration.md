# Configuration Guide

Agent Ulysses uses YAML configuration files in the `config/` directory. All settings can be overridden via CLI arguments or environment variables.

## File Structure

```
config/
├── default.yaml    # Run settings, HTTP, validation, scoring
├── keywords.yaml   # Keyword families and synonyms
├── sources.yaml    # Source registry and endpoints
└── profiles.yaml   # Mason institutional profiles
```

## default.yaml

### Run Settings

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `run.deadline_cutoff` | string | `2026-01-01` | Only include opportunities due on/after this date |
| `run.max_results` | int | `200` | Maximum opportunities in report |
| `run.dry_run` | bool | `false` | Search without writing output files |
| `run.output_dir` | string | `./output` | Output directory path |
| `run.filename_pattern` | string | `AgentUlysses_{date}_{time}` | Output filename pattern |

### Fetcher Settings

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `fetcher.user_agent` | string | `AgentUlysses/0.1...` | HTTP User-Agent header |
| `fetcher.timeout` | float | `30` | Request timeout (seconds) |
| `fetcher.max_retries` | int | `3` | Retry attempts per request |
| `fetcher.retry_backoff` | float | `2.0` | Backoff multiplier |
| `fetcher.rate_limit_delay` | float | `1.5` | Min delay between same-domain requests |
| `fetcher.verify_ssl` | bool | `true` | Verify SSL certificates |

### Scoring Weights

Weights must sum to 1.0:

| Weight | Default | Measures |
|--------|---------|----------|
| `relevance_weight` | 0.35 | Keyword/profile match |
| `time_sensitivity_weight` | 0.15 | Days until deadline |
| `award_size_weight` | 0.10 | Funding amount |
| `sponsor_prestige_weight` | 0.15 | Sponsor tier |
| `feasibility_weight` | 0.15 | Eligibility match |
| `confidence_weight` | 0.10 | Data completeness |

## Environment Variables

API keys and secrets should be set as environment variables:

```bash
export ULYSSES_SAM_GOV_API_KEY="your-key-here"
```

In YAML files, reference env vars with `${ENV_VAR:default}`:

```yaml
api_keys:
  sam_gov: "${ULYSSES_SAM_GOV_API_KEY:}"
```

## CLI Overrides

CLI arguments take highest priority:

```bash
agent-ulysses search \
  --deadline-cutoff 2026-06-01 \
  --max-results 50 \
  --output-dir /path/to/reports \
  --dry-run
```
