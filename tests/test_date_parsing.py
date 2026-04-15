"""Tests for date parsing and deadline filtering logic."""

from datetime import date

import pytest

from agent_ulysses.validate.validator import parse_deadline


class TestParseDeadline:
    """Tests for the deadline parser."""

    def test_standard_date(self):
        parsed, ambiguous = parse_deadline("2026-06-30")
        assert parsed == date(2026, 6, 30)
        assert ambiguous is False

    def test_us_format(self):
        parsed, ambiguous = parse_deadline("06/30/2026")
        assert parsed == date(2026, 6, 30)
        assert ambiguous is False

    def test_text_with_date(self):
        parsed, ambiguous = parse_deadline("Applications due by March 15, 2026")
        assert parsed == date(2026, 3, 15)
        assert ambiguous is False

    def test_rolling(self):
        parsed, ambiguous = parse_deadline("Rolling submissions accepted")
        assert parsed is None
        assert ambiguous is False  # Not ambiguous — it's explicitly rolling

    def test_open_until_further_notice(self):
        parsed, ambiguous = parse_deadline("Open until further notice")
        assert parsed is None
        assert ambiguous is False

    def test_continuous(self):
        parsed, ambiguous = parse_deadline("Continuous")
        assert parsed is None
        assert ambiguous is False

    def test_no_deadline(self):
        parsed, ambiguous = parse_deadline("No deadline")
        assert parsed is None
        assert ambiguous is False

    def test_empty_string(self):
        parsed, ambiguous = parse_deadline("")
        assert parsed is None
        assert ambiguous is True

    def test_none(self):
        parsed, ambiguous = parse_deadline(None)
        assert parsed is None
        assert ambiguous is True

    def test_garbage(self):
        parsed, ambiguous = parse_deadline("TBD check back later ???")
        assert parsed is None
        assert ambiguous is True

    def test_quarterly(self):
        parsed, ambiguous = parse_deadline("Quarterly review cycles")
        assert parsed is None
        assert ambiguous is False

    def test_multiple_deadlines_text(self):
        parsed, ambiguous = parse_deadline("Multiple deadlines throughout 2026")
        assert parsed is None
        assert ambiguous is False

    def test_iso_format(self):
        parsed, ambiguous = parse_deadline("2026-12-01")
        assert parsed == date(2026, 12, 1)
        assert ambiguous is False

    def test_date_with_time(self):
        parsed, ambiguous = parse_deadline("2026-06-30T23:59:59")
        assert parsed == date(2026, 6, 30)
        assert ambiguous is False


class TestDeadlineFiltering:
    """Tests for deadline cutoff filtering."""

    def test_future_deadline_passes(self):
        cutoff = date(2026, 1, 1)
        parsed, _ = parse_deadline("2026-06-30")
        assert parsed is not None
        assert parsed >= cutoff

    def test_past_deadline_fails(self):
        cutoff = date(2026, 1, 1)
        parsed, _ = parse_deadline("2025-12-31")
        assert parsed is not None
        assert parsed < cutoff

    def test_exact_cutoff_passes(self):
        cutoff = date(2026, 1, 1)
        parsed, _ = parse_deadline("2026-01-01")
        assert parsed is not None
        assert parsed >= cutoff
