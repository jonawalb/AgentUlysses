"""Tests for configuration loading."""

import os
from pathlib import Path

import pytest

from agent_ulysses.config import UlyssesConfig, _resolve_env_vars, deep_merge, load_yaml


class TestResolveEnvVars:
    """Tests for environment variable resolution."""

    def test_resolve_set_var(self, monkeypatch):
        monkeypatch.setenv("TEST_KEY", "secret123")
        result = _resolve_env_vars("${TEST_KEY}")
        assert result == "secret123"

    def test_resolve_with_default(self):
        result = _resolve_env_vars("${NONEXISTENT_VAR:fallback}")
        assert result == "fallback"

    def test_resolve_missing_no_default(self):
        result = _resolve_env_vars("${NONEXISTENT_VAR}")
        assert result == ""

    def test_resolve_in_dict(self, monkeypatch):
        monkeypatch.setenv("MY_API_KEY", "key123")
        data = {"api_key": "${MY_API_KEY}", "name": "test"}
        result = _resolve_env_vars(data)
        assert result["api_key"] == "key123"
        assert result["name"] == "test"

    def test_resolve_in_list(self, monkeypatch):
        monkeypatch.setenv("ITEM", "hello")
        data = ["${ITEM}", "world"]
        result = _resolve_env_vars(data)
        assert result == ["hello", "world"]

    def test_non_string_passthrough(self):
        assert _resolve_env_vars(42) == 42
        assert _resolve_env_vars(True) is True
        assert _resolve_env_vars(None) is None


class TestDeepMerge:
    """Tests for deep dictionary merging."""

    def test_simple_merge(self):
        result = deep_merge({"a": 1}, {"b": 2})
        assert result == {"a": 1, "b": 2}

    def test_override(self):
        result = deep_merge({"a": 1}, {"a": 2})
        assert result == {"a": 2}

    def test_nested_merge(self):
        base = {"run": {"timeout": 30, "dry_run": False}}
        override = {"run": {"dry_run": True}}
        result = deep_merge(base, override)
        assert result["run"]["timeout"] == 30
        assert result["run"]["dry_run"] is True


class TestUlyssesConfig:
    """Tests for the UlyssesConfig loader."""

    @pytest.fixture
    def config_dir(self):
        return Path(__file__).parent.parent / "config"

    def test_load_config(self, config_dir):
        config = UlyssesConfig(config_dir=config_dir)
        assert config.deadline_cutoff == "2026-01-01"
        assert config.max_results == 200

    def test_enabled_sources(self, config_dir):
        config = UlyssesConfig(config_dir=config_dir)
        sources = config.get_enabled_sources()
        assert "grants_gov" in sources
        assert len(sources) > 0

    def test_keyword_families(self, config_dir):
        config = UlyssesConfig(config_dir=config_dir)
        families = config.get_keyword_families()
        assert "national_security" in families
        assert "ai_and_technology" in families

    def test_profiles(self, config_dir):
        config = UlyssesConfig(config_dir=config_dir)
        profiles = config.get_profiles()
        assert "taiwan_security_monitor" in profiles
        assert "center_for_security_policy_studies" in profiles

    def test_overrides(self, config_dir):
        config = UlyssesConfig(
            config_dir=config_dir,
            overrides={"run": {"dry_run": True, "max_results": 50}},
        )
        assert config.dry_run is True
        assert config.max_results == 50

    def test_snapshot_redacts_keys(self, config_dir):
        config = UlyssesConfig(config_dir=config_dir)
        snapshot = config.to_snapshot()
        assert "api_keys" in snapshot.get("default", {})
        for key, value in snapshot["default"]["api_keys"].items():
            assert "REDACTED" in value or "not set" in value

    def test_missing_config_dir(self):
        with pytest.raises(FileNotFoundError):
            UlyssesConfig(config_dir=Path("/nonexistent/path"))
