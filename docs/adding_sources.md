# Adding a New Source

This guide explains how to add a new funding source to Agent Ulysses.

## Steps

### 1. Create the Adapter

Create a new file in `src/agent_ulysses/sources/`:

```python
# src/agent_ulysses/sources/my_source.py

import logging
from agent_ulysses.sources import register_source
from agent_ulysses.sources.base import BaseSourceAdapter
from agent_ulysses.models import Opportunity, OpportunityStatus, OpportunityType

logger = logging.getLogger("agent_ulysses.sources.my_source")


@register_source("my_source")
class MySourceAdapter(BaseSourceAdapter):
    """Adapter for My Funding Source."""

    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Search for opportunities.

        Args:
            keywords: Search keywords from the query builder.

        Returns:
            List of Opportunity objects.
        """
        opportunities = []

        # Your search logic here
        # Use self.fetcher for HTTP requests
        # Use self.base_url, self.search_config, etc.

        result = await self.fetcher.get(
            self.base_url,
            rate_limit_delay=self.rate_limit_delay,
        )

        if not result.is_success:
            self.logger.error("Failed: HTTP %d", result.status_code)
            return []

        # Parse the response and create Opportunity objects
        # ...

        return opportunities
```

### 2. Register the Import

Add the import to `src/agent_ulysses/sources/__init__.py`:

```python
from . import my_source  # noqa: E402, F401
```

### 3. Add Configuration

Add to `config/sources.yaml`:

```yaml
sources:
  my_source:
    enabled: true
    type: "api"  # or "web"
    adapter: "my_source"
    display_name: "My Funding Source"
    base_url: "https://api.example.com/search"
    description: "Description of the source"
    requires_api_key: false
    rate_limit_delay: 2.0
    search_config:
      # Source-specific settings
      keyword_families: ["national_security", "cyber"]
```

### 4. Write Tests

Add tests in `tests/test_my_source.py` covering:
- Successful API response parsing
- Error handling (HTTP errors, malformed data)
- Keyword filtering
- Opportunity field extraction

## Key Rules

1. **Never silently swallow errors** — log them explicitly
2. **Use `self._make_id(external_id)`** for namespaced IDs
3. **Respect rate limits** — pass `self.rate_limit_delay` to fetcher
4. **Return empty list on failure**, not raise (pipeline handles exceptions)
5. **Log what you're doing** — search URLs, result counts, skip reasons
6. **Use `self.search_config`** for source-specific settings from YAML

## Using the Generic Web Adapter

For simple web-scraped sources, you don't need a new adapter file. Just add to `sources.yaml` using the `generic_web` adapter:

```yaml
sources:
  my_web_source:
    enabled: true
    type: "web"
    adapter: "generic_web"
    display_name: "My Web Source"
    base_url: "https://example.com/funding"
    rate_limit_delay: 3.0
    search_config:
      parse_strategy: "link_list"
      link_selector: "a.funding-link"  # Optional CSS selector
      keyword_families: ["national_security"]
```
