"""
Domain Configuration Loader for SMT Guardrails.

Loads domain-specific regex pattern configurations from JSON files,
supporting multiple domains (HR, legal, medical, etc.) and a default fallback.
"""

import json
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.core.models import ComparisonOperator

logger = logging.getLogger(__name__)

# Default config directory
CONFIG_DIR = Path(__file__).parent.parent.parent / "data" / "domain_configs"

OPERATOR_MAP = {
    ">=": ComparisonOperator.GE,
    "<=": ComparisonOperator.LE,
    ">": ComparisonOperator.GT,
    "<": ComparisonOperator.LT,
    "=": ComparisonOperator.EQ,
    "!=": ComparisonOperator.NE,
}


class DomainConfig:
    """Parsed domain configuration with compiled regex patterns."""

    def __init__(self, raw: dict):
        self.domain: str = raw.get("domain", "default")
        self.display_name: str = raw.get("display_name", self.domain)
        self.description: str = raw.get("description", "")

        # Conditional patterns: list of (compiled_regex, label)
        self.conditional_patterns: List[Tuple[re.Pattern, str]] = []
        for p in raw.get("conditional_patterns", []):
            try:
                flags = re.UNICODE | (re.IGNORECASE if p.get("case_insensitive") else 0)
                self.conditional_patterns.append(
                    (re.compile(p["pattern"], flags), p.get("label", "rule"))
                )
            except re.error as e:
                logger.warning(f"Invalid conditional pattern '{p['pattern']}': {e}")

        # Universal patterns: list of (compiled_regex, label)
        self.universal_patterns: List[Tuple[re.Pattern, str]] = []
        for p in raw.get("universal_patterns", []):
            try:
                flags = re.UNICODE | (re.IGNORECASE if p.get("case_insensitive") else 0)
                self.universal_patterns.append(
                    (re.compile(p["pattern"], flags), p.get("label", "universal"))
                )
            except re.error as e:
                logger.warning(f"Invalid universal pattern '{p['pattern']}': {e}")

        # Comparison patterns: list of (compiled_regex, ComparisonOperator)
        self.comparison_patterns: List[Tuple[re.Pattern, ComparisonOperator]] = []
        for p in raw.get("comparison_patterns", []):
            op = OPERATOR_MAP.get(p.get("operator", ">="))
            if op:
                try:
                    self.comparison_patterns.append(
                        (re.compile(p["pattern"], re.UNICODE), op)
                    )
                except re.error as e:
                    logger.warning(f"Invalid comparison pattern '{p['pattern']}': {e}")

        # Boolean attribute patterns: dict of pattern_str -> (var_name, value)
        self.boolean_attribute_patterns: Dict[str, Tuple[str, bool]] = {}
        for pattern_str, info in raw.get("boolean_attribute_patterns", {}).items():
            self.boolean_attribute_patterns[pattern_str] = (
                info["var_name"],
                info["value"],
            )

        # Numeric attribute patterns: list of (compiled_regex, var_name, var_type, operator_or_None)
        self.numeric_attribute_patterns: List[Tuple[re.Pattern, str, str, Optional[ComparisonOperator]]] = []
        for p in raw.get("numeric_attribute_patterns", []):
            op = OPERATOR_MAP.get(p["operator"]) if p.get("operator") else None
            try:
                self.numeric_attribute_patterns.append(
                    (re.compile(p["pattern"], re.UNICODE), p["var_name"], p.get("var_type", "INT"), op)
                )
            except re.error as e:
                logger.warning(f"Invalid numeric pattern '{p['pattern']}': {e}")

        # Variable name mappings: list of (compiled_regex, var_name)
        self.variable_name_mappings: List[Tuple[re.Pattern, str]] = []
        for p in raw.get("variable_name_mappings", []):
            try:
                self.variable_name_mappings.append(
                    (re.compile(p["pattern"], re.UNICODE), p["var_name"])
                )
            except re.error as e:
                logger.warning(f"Invalid variable name mapping '{p['pattern']}': {e}")

        # Variable inference mappings (for inferring var name from text context in fallback)
        self.variable_inference_mappings: List[Tuple[re.Pattern, str]] = []
        for p in raw.get("variable_inference_mappings", []):
            try:
                self.variable_inference_mappings.append(
                    (re.compile(p["pattern"], re.UNICODE), p["var_name"])
                )
            except re.error as e:
                logger.warning(f"Invalid inference mapping '{p['pattern']}': {e}")

        # Known variables: dict of var_name -> (type_str, description)
        self.known_variables: Dict[str, Tuple[str, str]] = {}
        for var_name, info in raw.get("known_variables", {}).items():
            self.known_variables[var_name] = (
                info.get("type", "BOOL"),
                info.get("description", var_name),
            )

        # Rule indicators for warning generation
        self.rule_indicators: List[str] = raw.get("rule_indicators", [])


class DomainConfigLoader:
    """Loads and caches domain configurations from JSON files."""

    def __init__(self, config_dir: Optional[Path] = None):
        self._config_dir = config_dir or CONFIG_DIR
        self._cache: Dict[str, DomainConfig] = {}

    def _load_file(self, path: Path) -> Optional[DomainConfig]:
        """Load a single config file."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            config = DomainConfig(raw)
            logger.info(f"Loaded domain config: {config.domain} ({config.display_name})")
            return config
        except Exception as e:
            logger.error(f"Failed to load domain config {path}: {e}")
            return None

    def get_config(self, domain: str) -> DomainConfig:
        """
        Get configuration for a domain. Falls back to 'default' if not found.

        Args:
            domain: Domain identifier (e.g. 'hr', 'legal', 'medical', 'default')

        Returns:
            DomainConfig for the requested domain.
        """
        if domain in self._cache:
            return self._cache[domain]

        config_path = self._config_dir / f"{domain}.json"
        if config_path.exists():
            config = self._load_file(config_path)
            if config:
                self._cache[domain] = config
                return config

        # Fallback to default
        if domain != "default":
            logger.warning(f"Domain config '{domain}' not found, falling back to 'default'")
            return self.get_config("default")

        # If even default doesn't exist, return a minimal config
        logger.warning("Default domain config not found, using empty config")
        empty = DomainConfig({"domain": "default", "display_name": "默认（通用）"})
        self._cache["default"] = empty
        return empty

    def list_domains(self) -> List[Dict[str, str]]:
        """
        List all available domain configurations.

        Returns:
            List of dicts with 'domain', 'display_name', 'description' keys.
        """
        domains = []
        if not self._config_dir.exists():
            return domains

        for path in sorted(self._config_dir.glob("*.json")):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                domains.append({
                    "domain": raw.get("domain", path.stem),
                    "display_name": raw.get("display_name", path.stem),
                    "description": raw.get("description", ""),
                })
            except Exception as e:
                logger.warning(f"Failed to read domain config {path}: {e}")

        return domains

    def clear_cache(self):
        """Clear the config cache."""
        self._cache.clear()
