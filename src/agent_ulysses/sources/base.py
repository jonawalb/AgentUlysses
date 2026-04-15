"""Abstract base class for all source adapters.

Every adapter must implement the `search` method and return a list of
Opportunity objects. Adapters must never silently swallow errors.
"""

import abc
import logging
import time
from typing import Optional

from agent_ulysses.fetch.fetcher import Fetcher
from agent_ulysses.models import Opportunity, SourceHealth

logger = logging.getLogger("agent_ulysses.sources.base")


class BaseSourceAdapter(abc.ABC):
    """Abstract base class for source adapters.

    Args:
        source_name: Internal name of the source (matches sources.yaml key).
        source_config: Source configuration dict from sources.yaml.
        fetcher: Shared HTTP fetcher instance.
    """

    def __init__(
        self,
        source_name: str,
        source_config: dict,
        fetcher: Fetcher,
    ):
        self.source_name = source_name
        self.source_config = source_config
        self.fetcher = fetcher
        self.display_name = source_config.get("display_name", source_name)
        self.base_url = source_config.get("base_url", "")
        self.rate_limit_delay = source_config.get("rate_limit_delay")
        self.search_config = source_config.get("search_config", {})

        self.logger = logging.getLogger(f"agent_ulysses.sources.{source_name}")

    @abc.abstractmethod
    async def search(self, keywords: list[str]) -> list[Opportunity]:
        """Search this source for relevant opportunities.

        Args:
            keywords: List of search keywords/queries.

        Returns:
            List of opportunities found. May be empty.

        Raises:
            Any exception should be allowed to propagate — the pipeline
            handles source-level error catching and health reporting.
        """
        ...

    async def health_check(self) -> SourceHealth:
        """Check if this source is accessible.

        Returns:
            SourceHealth record.
        """
        start = time.monotonic()
        try:
            result = await self.fetcher.head(self.base_url)
            elapsed = time.monotonic() - start
            return SourceHealth(
                source_name=self.source_name,
                display_name=self.display_name,
                enabled=True,
                accessible=result.is_success,
                error_message=result.error,
                response_time_seconds=round(elapsed, 2),
            )
        except Exception as exc:
            elapsed = time.monotonic() - start
            return SourceHealth(
                source_name=self.source_name,
                display_name=self.display_name,
                enabled=True,
                accessible=False,
                error_message=str(exc),
                response_time_seconds=round(elapsed, 2),
            )

    def _make_id(self, external_id: str) -> str:
        """Create a namespaced opportunity ID.

        Args:
            external_id: Source-specific identifier.

        Returns:
            Namespaced ID string.
        """
        return f"{self.source_name}:{external_id}"
