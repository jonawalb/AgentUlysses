# Source Coverage Summary

## API-Based Sources

| Source | Adapter | API | Auth Required | Status |
|--------|---------|-----|---------------|--------|
| Grants.gov | `grants_gov` | REST POST search | No | Production |
| SAM.gov | `sam_gov` | REST GET search | Yes (API key) | Production |
| Challenge.gov | `challenge_gov` | REST GET | No | Production |

## Web-Scraped Sources

| Source | Adapter | Strategy | Notes |
|--------|---------|----------|-------|
| NSF | `nsf` | HTML parse | Opportunities page + keyword filter |
| DARPA | `generic_web` | SAM.gov web | Limited by JS rendering |
| ONR | `generic_web` | Link list | Funding opportunities page |
| DHS S&T | `generic_web` | Link list | S&T directorate page |
| Dept of State | `generic_web` | Link list | DRL bureau RFPs |
| NIST | `generic_web` | Link list | Grants and funding page |
| Carnegie Corp. | `generic_web` | Link list | Foundation grants page |
| MacArthur Found. | `generic_web` | Link list | Foundation grants page |
| Smith Richardson | `generic_web` | Link list | Programs page |
| Open Philanthropy | `generic_web` | Link list | RFPs page |

## Source-Specific Notes

### Grants.gov
- Primary federal grants database
- POST-based search API with keyword, agency, status filters
- Returns structured JSON with full opportunity metadata
- Agency codes filtered: DOD, DHS, DOS, DOE, DOC, DOJ, NASA, NSF, HHS, USAID

### SAM.gov
- System for Award Management — procurement/contract opportunities
- Requires free API key from https://api.sam.gov/
- Covers BAAs, RFPs, RFIs, solicitations
- Set `ULYSSES_SAM_GOV_API_KEY` environment variable

### NSF
- Scrapes the funding opportunities page
- Filters links by keyword relevance
- Limited metadata extraction from page structure
- Award search URL built but not fully scraped (fragile HTML)

### Generic Web Sources
- Configurable via `sources.yaml` without code changes
- `link_list` strategy: finds links matching funding URL patterns + keywords
- `sam_gov_web` strategy: attempts to parse SAM.gov rendered search results
- Fragile by nature — HTML structure changes require config updates

## Not Yet Implemented

These sources are identified as valuable but not yet connected:

| Source | Reason | Priority |
|--------|--------|----------|
| DARPA specific pages | JS-rendered, needs Playwright | High |
| AFRL | No public API | Medium |
| Army Research Office | Needs dedicated adapter | Medium |
| DOE Office of Science | Complex navigation | Medium |
| USAID | Recent reorganization | Low |
| Intelligence community | Mostly classified | Low |
| State/regional grants | Highly fragmented | Low |
| University consortium calls | No central listing | Low |
