"""Query builder with configurable keyword expansion.

Builds source-specific search queries from keyword families,
sponsor vocabulary, and profile-based targeting.
"""

import logging
from itertools import islice
from typing import Optional

logger = logging.getLogger("agent_ulysses.query")


class QueryBuilder:
    """Builds expanded search queries from keyword configuration.

    Args:
        keyword_families: Dict of family_name -> {primary: [...], synonyms: [...]}.
        sponsor_vocabulary: Dict of sponsor -> {extras: [...]}.
        profiles: Dict of profile_name -> profile_config.
    """

    def __init__(
        self,
        keyword_families: dict,
        sponsor_vocabulary: Optional[dict] = None,
        profiles: Optional[dict] = None,
    ):
        self.keyword_families = keyword_families
        self.sponsor_vocabulary = sponsor_vocabulary or {}
        self.profiles = profiles or {}

        # Build flat keyword index for quick lookup
        self._all_keywords: set[str] = set()
        for family in self.keyword_families.values():
            self._all_keywords.update(family.get("primary", []))
            self._all_keywords.update(family.get("synonyms", []))

        logger.info(
            "QueryBuilder initialized: %d families, %d unique keywords",
            len(self.keyword_families),
            len(self._all_keywords),
        )

    def get_all_keywords(self) -> list[str]:
        """Return all unique keywords across all families.

        Returns:
            Sorted list of all keywords.
        """
        return sorted(self._all_keywords)

    def get_family_keywords(self, family_name: str) -> list[str]:
        """Return all keywords for a specific family.

        Args:
            family_name: Name of the keyword family.

        Returns:
            Combined primary + synonym keywords for the family.

        Raises:
            KeyError: If family_name is not found.
        """
        family = self.keyword_families.get(family_name)
        if family is None:
            raise KeyError(f"Unknown keyword family: {family_name}")
        return family.get("primary", []) + family.get("synonyms", [])

    def get_families_for_source(
        self,
        source_config: dict,
        max_queries: int = 50,
    ) -> list[str]:
        """Build a list of search queries tailored for a specific source.

        Uses source-specific keyword families if configured, otherwise
        uses primary keywords from all families. Applies sponsor vocabulary
        overrides if the source has a matching sponsor name.

        Args:
            source_config: Source configuration dict from sources.yaml.
            max_queries: Maximum number of query terms to return.

        Returns:
            List of search query strings.
        """
        queries: list[str] = []
        search_cfg = source_config.get("search_config", {})

        # Check if source specifies particular keyword families
        target_families = search_cfg.get("keyword_families")

        if target_families:
            for family_name in target_families:
                if family_name in self.keyword_families:
                    queries.extend(
                        self.keyword_families[family_name].get("primary", [])
                    )
        else:
            # Use primary keywords from all families
            for family in self.keyword_families.values():
                queries.extend(family.get("primary", []))

        # Check for source-specific hardcoded keywords
        extra_keywords = search_cfg.get("search_keywords", [])
        queries.extend(extra_keywords)

        # Apply sponsor vocabulary if applicable
        adapter_name = source_config.get("adapter", "")
        if adapter_name in self.sponsor_vocabulary:
            extras = self.sponsor_vocabulary[adapter_name].get("extras", [])
            queries.extend(extras)

        # Deduplicate while preserving order
        seen: set[str] = set()
        unique_queries: list[str] = []
        for q in queries:
            q_lower = q.lower()
            if q_lower not in seen:
                seen.add(q_lower)
                unique_queries.append(q)

        result = list(islice(unique_queries, max_queries))
        logger.debug(
            "Built %d queries for source '%s' (from %d raw)",
            len(result),
            source_config.get("display_name", "unknown"),
            len(queries),
        )
        return result

    def get_profile_keywords(self, profile_name: str) -> list[str]:
        """Return all keywords relevant to a Mason profile.

        Combines profile-specific keywords with keywords from
        the profile's referenced keyword families.

        Args:
            profile_name: Name of the institutional profile.

        Returns:
            Deduplicated list of relevant keywords.
        """
        profile = self.profiles.get(profile_name, {})
        keywords: list[str] = list(profile.get("keywords", []))

        # Add keywords from referenced families
        for family_name in profile.get("keyword_families", []):
            if family_name in self.keyword_families:
                keywords.extend(
                    self.keyword_families[family_name].get("primary", [])
                )

        # Deduplicate
        seen: set[str] = set()
        unique: list[str] = []
        for kw in keywords:
            kw_lower = kw.lower()
            if kw_lower not in seen:
                seen.add(kw_lower)
                unique.append(kw)
        return unique

    def build_combined_query_string(
        self,
        families: Optional[list[str]] = None,
        max_terms: int = 10,
        join_operator: str = " OR ",
    ) -> str:
        """Build a single combined query string for sources that accept text search.

        Args:
            families: Specific families to use. None = all primary keywords.
            max_terms: Maximum terms to include.
            join_operator: How to join terms (e.g., " OR ", " AND ").

        Returns:
            Combined query string.
        """
        terms: list[str] = []
        target = families or list(self.keyword_families.keys())

        for family_name in target:
            family = self.keyword_families.get(family_name, {})
            # Use only primary keywords for combined queries to stay focused
            terms.extend(family.get("primary", []))

        # Deduplicate and limit
        seen: set[str] = set()
        unique: list[str] = []
        for t in terms:
            t_lower = t.lower()
            if t_lower not in seen:
                seen.add(t_lower)
                unique.append(f'"{t}"')

        limited = unique[:max_terms]
        result = join_operator.join(limited)
        logger.debug("Combined query (%d terms): %s", len(limited), result[:200])
        return result
