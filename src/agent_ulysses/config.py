"""Configuration loader for Agent Ulysses.

Loads YAML configuration files and resolves environment variable references.
Supports layered config: defaults → user overrides → env vars → CLI args.
"""

import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger("agent_ulysses.config")

# Pattern to match ${ENV_VAR:default} or ${ENV_VAR}
_ENV_PATTERN = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)(?::([^}]*))?\}")

# Default config directory — try project root first, then relative to package
def _find_config_dir() -> Path:
    """Find the config directory by searching upward from the package location."""
    # Try project root (works for editable installs and running from project dir)
    candidates = [
        Path.cwd() / "config",
        Path(__file__).resolve().parent.parent.parent / "config",
        Path(__file__).resolve().parent / "config",
    ]
    for candidate in candidates:
        if candidate.is_dir() and (candidate / "default.yaml").exists():
            return candidate
    # Fallback to cwd/config
    return Path.cwd() / "config"

_DEFAULT_CONFIG_DIR = _find_config_dir()


def _resolve_env_vars(value: Any) -> Any:
    """Recursively resolve ${ENV_VAR:default} patterns in config values.

    Args:
        value: Config value that may contain env var references.

    Returns:
        Resolved value with env vars substituted.
    """
    if isinstance(value, str):
        def _replacer(match: re.Match) -> str:
            env_name = match.group(1)
            default = match.group(2) if match.group(2) is not None else ""
            resolved = os.environ.get(env_name, default)
            if not resolved and default == "":
                logger.debug("Env var %s not set and no default provided", env_name)
            return resolved

        return _ENV_PATTERN.sub(_replacer, value)
    elif isinstance(value, dict):
        return {k: _resolve_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_resolve_env_vars(item) for item in value]
    return value


def load_yaml(path: Path) -> dict:
    """Load a YAML file with error reporting.

    Args:
        path: Path to the YAML file.

    Returns:
        Parsed dictionary.

    Raises:
        FileNotFoundError: If file does not exist.
        yaml.YAMLError: If file is malformed.
    """
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        logger.warning("Config file %s is empty, returning empty dict", path)
        return {}
    return data


def deep_merge(base: dict, override: dict) -> dict:
    """Deep-merge two dictionaries. Override wins on conflicts.

    Args:
        base: Base dictionary.
        override: Override dictionary (wins on key conflicts).

    Returns:
        Merged dictionary.
    """
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class UlyssesConfig:
    """Central configuration object for Agent Ulysses.

    Loads from YAML files and resolves environment variables.
    Provides typed access to configuration sections.
    """

    def __init__(
        self,
        config_dir: Optional[Path] = None,
        overrides: Optional[dict] = None,
    ):
        """Initialize configuration.

        Args:
            config_dir: Directory containing YAML config files.
                        Defaults to the project's config/ directory.
            overrides: Dictionary of overrides applied after file loading.
        """
        self.config_dir = Path(config_dir) if config_dir else _DEFAULT_CONFIG_DIR

        if not self.config_dir.is_dir():
            raise FileNotFoundError(f"Config directory not found: {self.config_dir}")

        logger.info("Loading config from %s", self.config_dir)

        # Load each config file
        self._raw_default = load_yaml(self.config_dir / "default.yaml")
        self._raw_keywords = load_yaml(self.config_dir / "keywords.yaml")
        self._raw_sources = load_yaml(self.config_dir / "sources.yaml")
        self._raw_profiles = load_yaml(self.config_dir / "profiles.yaml")

        # Apply overrides if provided
        if overrides:
            self._raw_default = deep_merge(self._raw_default, overrides)

        # Resolve environment variables in all configs
        self.default = _resolve_env_vars(self._raw_default)
        self.keywords = _resolve_env_vars(self._raw_keywords)
        self.sources = _resolve_env_vars(self._raw_sources)
        self.profiles = _resolve_env_vars(self._raw_profiles)

        logger.info(
            "Config loaded: %d sources, %d keyword families, %d profiles",
            len(self.get_enabled_sources()),
            len(self.keywords.get("keyword_families", {})),
            len(self.profiles.get("profiles", {})),
        )

    # --- Typed accessors ---

    def get(self, section: str, key: str, default: Any = None) -> Any:
        """Get a value from the default config by section and key.

        Args:
            section: Top-level section name.
            key: Key within the section.
            default: Fallback if not found.

        Returns:
            Config value or default.
        """
        return self.default.get(section, {}).get(key, default)

    def get_enabled_sources(self) -> dict:
        """Return only enabled source configurations.

        Returns:
            Dict of source_name -> source_config for enabled sources.
        """
        all_sources = self.sources.get("sources", {})
        return {
            name: cfg
            for name, cfg in all_sources.items()
            if cfg.get("enabled", False)
        }

    def get_keyword_families(self) -> dict:
        """Return keyword families configuration.

        Returns:
            Dict of family_name -> {primary: [...], synonyms: [...]}.
        """
        return self.keywords.get("keyword_families", {})

    def get_sponsor_vocabulary(self) -> dict:
        """Return sponsor-specific vocabulary overrides.

        Returns:
            Dict of sponsor_name -> {extras: [...]}.
        """
        return self.keywords.get("sponsor_vocabulary", {})

    def get_profiles(self) -> dict:
        """Return Mason institutional profiles.

        Returns:
            Dict of profile_name -> profile_config.
        """
        return self.profiles.get("profiles", {})

    def get_institution(self) -> dict:
        """Return institution metadata.

        Returns:
            Dict with name, school, location, etc.
        """
        return self.profiles.get("institution", {})

    @property
    def deadline_cutoff(self) -> str:
        """Return the deadline cutoff date string."""
        return self.get("run", "deadline_cutoff", "2026-01-01")

    @property
    def output_dir(self) -> str:
        """Return the output directory path."""
        return self.get("run", "output_dir", "./output")

    @property
    def filename_pattern(self) -> str:
        """Return the output filename pattern."""
        return self.get("run", "filename_pattern", "AgentUlysses_{date}_{time}")

    @property
    def dry_run(self) -> bool:
        """Return whether this is a dry run."""
        return self.get("run", "dry_run", False)

    @property
    def max_results(self) -> int:
        """Return maximum results to include in report."""
        return self.get("run", "max_results", 200)

    def to_snapshot(self) -> dict:
        """Return a serializable snapshot of the full config for audit logging.

        Returns:
            Dict containing all config sections (with API keys redacted).
        """
        snapshot = {
            "default": self.default,
            "sources_enabled": list(self.get_enabled_sources().keys()),
            "keyword_families": list(self.get_keyword_families().keys()),
            "profiles": list(self.get_profiles().keys()),
        }
        # Redact API keys
        if "api_keys" in snapshot.get("default", {}):
            snapshot["default"]["api_keys"] = {
                k: "***REDACTED***" if v else "(not set)"
                for k, v in snapshot["default"]["api_keys"].items()
            }
        return snapshot
