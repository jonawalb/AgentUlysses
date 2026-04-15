# Output Schema Documentation

## JSON Schema

The JSON output contains the complete run data:

```json
{
  "metadata": {
    "run_id": "run_20260414_120000_abc123",
    "run_start": "2026-04-14T12:00:00",
    "run_end": "2026-04-14T12:15:00",
    "deadline_cutoff": "2026-01-01",
    "sources_checked": 15,
    "sources_accessible": 13,
    "sources_failed": 2,
    "total_opportunities_found": 340,
    "total_after_dedup": 280,
    "total_validated": 210,
    "total_included": 185,
    "total_excluded": 155,
    "dry_run": false,
    "query_keywords_used": ["national security", "..."]
  },
  "opportunities": [
    {
      "id": "grants_gov:12345",
      "title": "...",
      "description": "...",
      "sponsor": "Department of Defense",
      "sponsor_agency_code": "DOD",
      "sub_agency": "DARPA",
      "posted_date": "2026-01-15",
      "deadline": "2026-06-30",
      "deadline_text": "06/30/2026",
      "close_date": "2026-06-30",
      "status": "open",
      "opportunity_type": "grant",
      "award_ceiling": 5000000.0,
      "award_floor": 500000.0,
      "estimated_total_funding": 25000000.0,
      "indirect_cost_notes": null,
      "eligible_applicants": "...",
      "eligibility_notes": null,
      "source_name": "grants_gov",
      "source_display_name": "Grants.gov",
      "source_url": "https://www.grants.gov/...",
      "application_url": "https://...",
      "relevance_score": 0.7500,
      "relevance_rationale": "Strong fit for...",
      "matched_profiles": ["taiwan_security_monitor", "cyber_ai_faculty"],
      "matched_keywords": ["national security", "AI", "defense"],
      "suggested_mason_fit": "Taiwan Security Monitor; Cyber and AI Faculty",
      "priority_flags": ["High Priority"],
      "recommended_next_step": "Review immediately...",
      "confidence_score": 0.8750,
      "composite_score": 0.7200,
      "validation": {
        "is_valid": true,
        "url_accessible": true,
        "url_status_code": 200,
        "deadline_verified": true,
        "deadline_is_future": true,
        "deadline_is_ambiguous": false,
        "status_verified": true,
        "exclusion_reason": null,
        "validation_notes": ["Page contains active indicator: 'apply now'"]
      },
      "date_accessed": "2026-04-14T12:05:00",
      "keywords_from_source": ["AI", "defense"],
      "cfda_numbers": ["12.345"],
      "funding_opportunity_number": "W911NF-26-S-0001"
    }
  ],
  "excluded": [
    {
      "title": "...",
      "sponsor": "...",
      "source_name": "grants_gov",
      "source_url": "...",
      "exclusion_reason": "deadline_expired",
      "exclusion_detail": "Deadline 2025-12-31 before cutoff 2026-01-01",
      "date_accessed": "2026-04-14T12:05:00"
    }
  ],
  "source_health": [
    {
      "source_name": "grants_gov",
      "display_name": "Grants.gov",
      "enabled": true,
      "accessible": true,
      "error_message": null,
      "opportunities_found": 120,
      "opportunities_after_filter": 45,
      "response_time_seconds": 8.5
    }
  ],
  "duplicate_resolutions": [
    {
      "action": "excluded",
      "kept": "grants_gov:12345",
      "removed": "generic_web:12345_dup",
      "match_type": "url_exact",
      "match_detail": "URL matches kept[0]"
    }
  ]
}
```

## CSV Schema

### Opportunities CSV

| Column | Type | Description |
|--------|------|-------------|
| id | string | Unique identifier (source:id) |
| title | string | Opportunity title |
| sponsor | string | Funding agency/organization |
| sub_agency | string | Sub-agency if applicable |
| deadline | date | ISO date or empty |
| deadline_text | string | Raw deadline text |
| status | enum | open/rolling/forecasted/unknown |
| opportunity_type | enum | grant/baa/rfp/contract/etc |
| award_ceiling | float | Maximum award amount |
| award_floor | float | Minimum award amount |
| estimated_total_funding | float | Total program funding |
| eligibility_notes | string | Eligibility information |
| source_name | string | Internal source name |
| source_url | string | Live URL to opportunity |
| application_url | string | Application portal URL |
| relevance_score | float | 0.0-1.0 Mason relevance |
| composite_score | float | 0.0-1.0 weighted score |
| confidence_score | float | 0.0-1.0 data confidence |
| priority_flags | string | Semicolon-separated flags |
| matched_profiles | string | Semicolon-separated profiles |
| matched_keywords | string | Semicolon-separated keywords |
| relevance_rationale | string | Why relevant to Mason |
| suggested_mason_fit | string | Suggested Mason unit |
| recommended_next_step | string | Action recommendation |
| funding_opportunity_number | string | Official opportunity number |
| date_accessed | datetime | When data was retrieved |

### Excluded CSV

| Column | Type | Description |
|--------|------|-------------|
| title | string | Opportunity title |
| sponsor | string | Sponsor name |
| source_name | string | Source adapter name |
| source_url | string | Original URL |
| exclusion_reason | enum | Why excluded (see codes below) |
| exclusion_detail | string | Detailed explanation |
| date_accessed | datetime | When accessed |

## Exclusion Reason Codes

| Code | Meaning |
|------|---------|
| `deadline_expired` | Deadline before configured cutoff |
| `status_closed` | Source page indicates closed |
| `notice_archived` | Archived notice |
| `below_relevance_threshold` | Relevance score too low |
| `duplicate_entry` | Duplicate of another listing |
| `url_not_accessible` | Source URL returned error |
| `could_not_parse` | Failed to extract data |
| `no_deadline_found` | No deadline and not marked rolling |
| `not_eligible_for_universities` | Not open to universities |
| `ambiguous_status_excluded` | Status could not be verified |

## Priority Flags

| Flag | Meaning |
|------|---------|
| `High Priority` | High composite score + strong relevance |
| `Strong Fit` | Good composite score + moderate relevance |
| `Worth Monitoring` | Moderate score, may become relevant |
| `Needs Human Review` | Ambiguous data requiring verification |
| `Ambiguous Deadline` | Deadline could not be parsed |
| `Rolling Opportunity` | No fixed deadline |
| `Requires Institutional Eligibility Check` | Eligibility unclear for universities |
