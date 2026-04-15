"""Tests for query builder and keyword expansion."""

import pytest

from agent_ulysses.query.builder import QueryBuilder


@pytest.fixture
def builder(keyword_families, profiles):
    return QueryBuilder(
        keyword_families=keyword_families,
        sponsor_vocabulary={
            "darpa": {"extras": ["breakthrough technology"]},
            "nsf": {"extras": ["fundamental research"]},
        },
        profiles=profiles,
    )


class TestQueryBuilder:
    """Tests for the QueryBuilder."""

    def test_all_keywords(self, builder):
        all_kw = builder.get_all_keywords()
        assert len(all_kw) > 0
        assert "national security" in all_kw
        assert "cybersecurity" in all_kw

    def test_family_keywords(self, builder):
        kws = builder.get_family_keywords("cyber")
        assert "cybersecurity" in kws
        assert "information security" in kws

    def test_unknown_family_raises(self, builder):
        with pytest.raises(KeyError):
            builder.get_family_keywords("nonexistent_family")

    def test_source_queries_all_families(self, builder):
        source_cfg = {"display_name": "Test Source", "search_config": {}}
        queries = builder.get_families_for_source(source_cfg)
        assert len(queries) > 0
        # Should include primary keywords from all families
        assert any("national security" in q.lower() for q in queries)
        assert any("cybersecurity" in q.lower() for q in queries)

    def test_source_queries_specific_families(self, builder):
        source_cfg = {
            "display_name": "Cyber Source",
            "search_config": {"keyword_families": ["cyber"]},
        }
        queries = builder.get_families_for_source(source_cfg)
        assert any("cybersecurity" in q.lower() for q in queries)
        # Should NOT include unrelated families
        assert not any("taiwan" in q.lower() for q in queries)

    def test_sponsor_vocabulary_applied(self, builder):
        source_cfg = {
            "adapter": "darpa",
            "display_name": "DARPA",
            "search_config": {},
        }
        queries = builder.get_families_for_source(source_cfg)
        assert "breakthrough technology" in queries

    def test_source_extra_keywords(self, builder):
        source_cfg = {
            "display_name": "Custom",
            "search_config": {"search_keywords": ["custom term"]},
        }
        queries = builder.get_families_for_source(source_cfg)
        assert "custom term" in queries

    def test_max_queries_limit(self, builder):
        source_cfg = {"display_name": "Test", "search_config": {}}
        queries = builder.get_families_for_source(source_cfg, max_queries=5)
        assert len(queries) <= 5

    def test_deduplication(self, builder):
        source_cfg = {
            "display_name": "Test",
            "search_config": {"search_keywords": ["national security"]},
        }
        queries = builder.get_families_for_source(source_cfg)
        # "national security" appears in both families and extra keywords
        assert queries.count("national security") <= 1

    def test_profile_keywords(self, builder):
        kws = builder.get_profile_keywords("taiwan_security_monitor")
        assert "Taiwan" in kws
        assert "Indo-Pacific security" in kws  # From indo_pacific family

    def test_combined_query_string(self, builder):
        query = builder.build_combined_query_string(
            families=["cyber", "ai_and_technology"],
            max_terms=4,
            join_operator=" OR ",
        )
        assert " OR " in query
        assert '"' in query  # Terms should be quoted
