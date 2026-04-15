"""Tests for duplicate detection and resolution."""

from datetime import date

import pytest

from agent_ulysses.dedup.deduplicator import Deduplicator, normalize_url
from agent_ulysses.models import (
    ExclusionReason,
    Opportunity,
    OpportunityStatus,
)


class TestNormalizeUrl:
    """Tests for URL normalization."""

    def test_strip_trailing_slash(self):
        assert normalize_url("https://example.com/path/") == "https://example.com/path"

    def test_lowercase(self):
        assert normalize_url("https://Example.COM/Path") == "https://example.com/path"

    def test_strip_query_params(self):
        assert normalize_url("https://example.com/path?foo=bar") == "https://example.com/path"

    def test_strip_fragment(self):
        assert normalize_url("https://example.com/path#section") == "https://example.com/path"

    def test_none(self):
        assert normalize_url(None) is None

    def test_empty(self):
        assert normalize_url("") is None


class TestDeduplicator:
    """Tests for the Deduplicator."""

    def _make_opp(self, id: str, title: str, url: str, **kwargs) -> Opportunity:
        return Opportunity(
            id=id,
            title=title,
            sponsor=kwargs.get("sponsor", "Test"),
            source_name=kwargs.get("source_name", "test"),
            source_url=url,
            deadline=kwargs.get("deadline"),
            description=kwargs.get("description"),
        )

    def test_exact_url_duplicate(self):
        dedup = Deduplicator()
        opps = [
            self._make_opp("a:1", "Grant A", "https://example.com/grant/1"),
            self._make_opp("b:1", "Grant A", "https://example.com/grant/1"),
        ]
        kept, excluded, resolutions = dedup.deduplicate(opps)
        assert len(kept) == 1
        assert len(excluded) == 1
        assert excluded[0].exclusion_reason == ExclusionReason.DUPLICATE

    def test_url_normalization_duplicate(self):
        dedup = Deduplicator(url_normalization=True)
        opps = [
            self._make_opp("a:1", "Grant A", "https://example.com/grant/1/"),
            self._make_opp("b:1", "Grant A", "https://Example.COM/grant/1?ref=foo"),
        ]
        kept, excluded, _ = dedup.deduplicate(opps)
        assert len(kept) == 1
        assert len(excluded) == 1

    def test_fuzzy_title_duplicate(self):
        dedup = Deduplicator(title_similarity_threshold=80)
        opps = [
            self._make_opp("a:1", "National Security AI Research Initiative", "https://a.com/1"),
            self._make_opp("b:1", "National Security AI Research Initiative (NSAIRI)", "https://b.com/2"),
        ]
        kept, excluded, _ = dedup.deduplicate(opps)
        assert len(kept) == 1
        assert len(excluded) == 1

    def test_different_titles_kept(self):
        dedup = Deduplicator(title_similarity_threshold=85)
        opps = [
            self._make_opp("a:1", "Cybersecurity Research Grant", "https://a.com/1"),
            self._make_opp("b:1", "AI Ethics Fellowship", "https://b.com/2"),
        ]
        kept, excluded, _ = dedup.deduplicate(opps)
        assert len(kept) == 2
        assert len(excluded) == 0

    def test_more_complete_record_wins(self):
        dedup = Deduplicator()
        opps = [
            self._make_opp("a:1", "Grant A", "https://example.com/1", sponsor="DOD"),
            self._make_opp(
                "b:1", "Grant A", "https://example.com/1",
                sponsor="Department of Defense",
                description="Detailed description of the grant",
                deadline=date(2026, 6, 30),
            ),
        ]
        kept, excluded, resolutions = dedup.deduplicate(opps)
        assert len(kept) == 1
        # The more complete record (b:1) should be kept
        assert kept[0].id == "b:1"
        assert kept[0].description is not None

    def test_empty_list(self):
        dedup = Deduplicator()
        kept, excluded, resolutions = dedup.deduplicate([])
        assert kept == []
        assert excluded == []
        assert resolutions == []

    def test_single_item(self):
        dedup = Deduplicator()
        opps = [self._make_opp("a:1", "Solo Grant", "https://a.com/1")]
        kept, excluded, _ = dedup.deduplicate(opps)
        assert len(kept) == 1
        assert len(excluded) == 0

    def test_resolution_audit_records(self):
        dedup = Deduplicator()
        opps = [
            self._make_opp("a:1", "Grant A", "https://example.com/1"),
            self._make_opp("b:1", "Grant A", "https://example.com/1"),
        ]
        _, _, resolutions = dedup.deduplicate(opps)
        assert len(resolutions) == 1
        assert "match_type" in resolutions[0]
        assert "kept" in resolutions[0]
        assert "removed" in resolutions[0]
