"""
Variable Extractor for SMT Guardrails.

This module provides functionality to extract variable definitions from parsed documents,
identifying entities and their attributes from natural language.
Supports domain-specific and default (generic) configurations.
"""

import re
import uuid
from typing import List, Optional, Tuple, Dict, Set

from src.core.domain_config import DomainConfig, DomainConfigLoader
from src.core.models import (
    EnumOption,
    ExtractionWarning,
    ParsedDocument,
    SourceLocation,
    Variable,
    VariableExtractionResult,
    VariableType,
)


class VariableExtractor:
    """
    Extractor for variable definitions from parsed documents.

    Uses a DomainConfig to drive pattern matching for known variables,
    making it configurable per domain without code changes.
    """

    # Explicit variable definition patterns (domain-independent)
    EXPLICIT_VAR_PATTERNS = [
        re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_]*)\s*[:：]\s*(.+?)(?:[,，]\s*(?:类型(?:为|是)?\s*|type\s+(?:is\s+)?)?(BOOL|INT|NUMBER|ENUM|布尔|整数|数值|枚举))?(?:[,，。\n]|$)",
            re.UNICODE | re.IGNORECASE,
        ),
    ]

    # Enum patterns (domain-independent)
    ENUM_PATTERNS = [
        re.compile(r"(?:枚举值|选项|可选值)(?:包括|有|为)?[：:]\s*(.+?)(?:[。\n]|$)", re.UNICODE),
        re.compile(r"可以是\s*(.+?)(?:[。\n]|$)", re.UNICODE),
        re.compile(r"(?:options|choices|values)\s*(?:include)?[：:]\s*(.+?)(?:[。\n]|$)", re.UNICODE | re.IGNORECASE),
        re.compile(r"can\s+be\s+(.+?)(?:[。\n]|$)", re.UNICODE | re.IGNORECASE),
    ]

    TYPE_MAPPING = {
        "布尔": VariableType.BOOL,
        "整数": VariableType.INT,
        "数值": VariableType.NUMBER,
        "枚举": VariableType.ENUM,
        "bool": VariableType.BOOL,
        "int": VariableType.INT,
        "number": VariableType.NUMBER,
        "enum": VariableType.ENUM,
    }

    def __init__(self, domain_config: Optional[DomainConfig] = None):
        """
        Initialize VariableExtractor.

        Args:
            domain_config: Domain-specific config. If None, loads 'default'.
        """
        if domain_config is None:
            loader = DomainConfigLoader()
            domain_config = loader.get_config("default")
        self._config = domain_config

    def _normalize_type(self, type_str: Optional[str]) -> Optional[VariableType]:
        """Normalize type string to VariableType."""
        if not type_str:
            return None
        type_str = type_str.strip().lower()
        return self.TYPE_MAPPING.get(type_str)

    def _extract_enum_options(self, text: str) -> List[EnumOption]:
        """Extract enum options from text."""
        options = []
        for pattern in self.ENUM_PATTERNS:
            match = pattern.search(text)
            if match:
                options_text = match.group(1)
                option_values = re.split(r"[、,，/或|]", options_text)
                for val in option_values:
                    val = val.strip()
                    if val:
                        options.append(EnumOption(value=val))
                if options:
                    return options
        return options

    def _extract_variables_from_rules(
        self,
        text: str,
        document_id: str,
        section_index: int,
    ) -> List[Variable]:
        """Extract variables implied by rule patterns in text using domain config."""
        variables = []
        found_vars: Set[str] = set()

        sentences = re.split(r"[。\n]", text)

        for line_num, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue

            source_location = SourceLocation(
                document_id=document_id,
                section_index=section_index,
                line_number=line_num,
            )

            # Check numeric attribute patterns from domain config
            for pattern, var_name, var_type_str, _ in self._config.numeric_attribute_patterns:
                if re.search(pattern, sentence) and var_name not in found_vars:
                    found_vars.add(var_name)
                    var_type = VariableType[var_type_str] if var_type_str in VariableType.__members__ else VariableType.INT
                    desc = self._config.known_variables.get(var_name, (None, sentence[:50]))[1]
                    variables.append(Variable(
                        id=str(uuid.uuid4()),
                        name=var_name,
                        type=var_type,
                        description=desc,
                        enum_options=None,
                        source_text=sentence,
                        source_location=source_location,
                        translation_hints=None,
                    ))

            # Check boolean attribute patterns from domain config
            for pattern_str, (var_name, value) in self._config.boolean_attribute_patterns.items():
                if re.search(pattern_str, sentence) and var_name not in found_vars:
                    found_vars.add(var_name)
                    desc = self._config.known_variables.get(var_name, (None, sentence[:50]))[1]
                    variables.append(Variable(
                        id=str(uuid.uuid4()),
                        name=var_name,
                        type=VariableType.BOOL,
                        description=desc,
                        enum_options=None,
                        source_text=sentence,
                        source_location=source_location,
                        translation_hints=None,
                    ))

        return variables

    def _extract_explicit_variables(
        self,
        text: str,
        document_id: str,
        section_index: int,
    ) -> Tuple[List[Variable], List[ExtractionWarning]]:
        """Extract explicitly defined variables (variable_name: description format)."""
        variables = []
        warnings = []

        lines = text.split("\n")

        for line_num, line in enumerate(lines):
            line = line.strip()
            if not line:
                continue

            source_location = SourceLocation(
                document_id=document_id,
                section_index=section_index,
                line_number=line_num,
            )

            for pattern in self.EXPLICIT_VAR_PATTERNS:
                match = pattern.search(line)
                if match:
                    name = match.group(1).strip()
                    description = match.group(2).strip()
                    type_str = match.group(3) if len(match.groups()) >= 3 else None

                    var_type = self._normalize_type(type_str)

                    enum_options = self._extract_enum_options(line)
                    if enum_options:
                        var_type = VariableType.ENUM
                    elif not var_type:
                        var_type = self._infer_type(description)

                    variables.append(Variable(
                        id=str(uuid.uuid4()),
                        name=name,
                        type=var_type,
                        description=description,
                        enum_options=enum_options if enum_options else None,
                        source_text=line,
                        source_location=source_location,
                        translation_hints=None,
                    ))
                    break

        return variables, warnings

    def _infer_type(self, description: str) -> VariableType:
        """Infer variable type from description."""
        desc_lower = description.lower()

        if any(ind in desc_lower for ind in ["枚举", "选项", "可选", "包括", "enum", "option"]):
            return VariableType.ENUM
        if any(ind in desc_lower for ind in ["是否", "布尔", "true", "false", "boolean"]):
            return VariableType.BOOL
        if any(ind in desc_lower for ind in ["整数", "个数", "数量", "天数", "年数", "integer", "count"]):
            return VariableType.INT
        if any(ind in desc_lower for ind in ["数值", "金额", "价格", "decimal", "amount"]):
            return VariableType.NUMBER

        return VariableType.BOOL

    def extract_variables(self, document: ParsedDocument) -> VariableExtractionResult:
        """Extract variable definitions from a parsed document."""
        all_variables: List[Variable] = []
        all_warnings: List[ExtractionWarning] = []
        found_names: Set[str] = set()

        for section_idx, section in enumerate(document.sections):
            explicit_vars, warnings = self._extract_explicit_variables(
                section.content, document.id, section_idx,
            )
            for var in explicit_vars:
                if var.name not in found_names:
                    found_names.add(var.name)
                    all_variables.append(var)
            all_warnings.extend(warnings)

            implied_vars = self._extract_variables_from_rules(
                section.content, document.id, section_idx,
            )
            for var in implied_vars:
                if var.name not in found_names:
                    found_names.add(var.name)
                    all_variables.append(var)

        return VariableExtractionResult(
            variables=all_variables,
            warnings=all_warnings,
        )

    def extract_from_rule_extractor(
        self,
        extracted_vars: Dict[str, dict],
        document_id: str,
    ) -> List[Variable]:
        """Create Variable objects from variables extracted by RuleExtractor."""
        variables = []

        for var_name, var_info in extracted_vars.items():
            var_type_str = var_info.get("type", "BOOL")
            var_type = VariableType[var_type_str] if var_type_str in VariableType.__members__ else VariableType.BOOL

            # Check domain config known variables
            if var_name in self._config.known_variables:
                known_type_str, known_desc = self._config.known_variables[var_name]
                var_type = VariableType[known_type_str] if known_type_str in VariableType.__members__ else var_type
                description = known_desc
            else:
                description = var_info.get("description", var_name)

            variables.append(Variable(
                id=str(uuid.uuid4()),
                name=var_name,
                type=var_type,
                description=description,
                enum_options=None,
                source_text=var_info.get("description", ""),
                source_location=SourceLocation(
                    document_id=document_id,
                    section_index=0,
                    line_number=0,
                ),
                translation_hints=None,
            ))

        return variables

    def validate_variable(self, variable: Variable) -> bool:
        """Validate that a variable definition is complete and well-formed."""
        if not variable.name:
            return False
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", variable.name):
            return False
        if not variable.type:
            return False
        if variable.type == VariableType.ENUM and not variable.enum_options:
            return False
        return True

    def validate_enum_options(self, variable: Variable) -> bool:
        """Validate enum options for an ENUM type variable."""
        if variable.type != VariableType.ENUM:
            return True
        if not variable.enum_options or len(variable.enum_options) == 0:
            return False
        values = [opt.value for opt in variable.enum_options]
        return len(values) == len(set(values))
