"""
Rule Extractor for SMT Guardrails.

This module provides functionality to extract rules from parsed documents,
identifying entities, variables, and logical relationships from natural language.
Supports domain-specific and default (generic) regex configurations.
"""

import re
import uuid
from typing import List, Optional, Tuple, Dict

from src.core.domain_config import DomainConfig, DomainConfigLoader
from src.core.models import (
    ComparisonOperator,
    Conclusion,
    Condition,
    ExtractionWarning,
    ParsedDocument,
    Rule,
    RuleExtractionResult,
    RuleType,
    SourceLocation,
)


class RuleExtractor:
    """
    Extractor for rules from parsed documents.

    Uses a DomainConfig to drive all pattern matching, making it
    configurable per domain without code changes.
    """

    def __init__(self, domain_config: Optional[DomainConfig] = None):
        """
        Initialize RuleExtractor.

        Args:
            domain_config: Domain-specific config. If None, loads 'default'.
        """
        if domain_config is None:
            loader = DomainConfigLoader()
            domain_config = loader.get_config("default")
        self._config = domain_config
        self.extracted_variables: Dict[str, dict] = {}

    def _extract_numeric_constraint(self, text: str) -> Optional[Tuple[str, str, float, ComparisonOperator]]:
        """Extract numeric constraint using domain config patterns."""
        # Priority 1: domain-specific numeric attribute patterns
        for pattern, var_name, var_type, fixed_op in self._config.numeric_attribute_patterns:
            match = re.search(pattern, text)
            if match:
                value = float(match.group(1))
                operator = fixed_op if fixed_op else self._infer_operator(text)
                return (var_name, var_type, value, operator)

        # Priority 2: generic comparison patterns (fallback)
        for pattern, operator in self._config.comparison_patterns:
            match = re.search(pattern, text)
            if match:
                value = float(match.group(1))
                var_name = self._infer_variable_name(text)
                return (var_name, "INT", value, operator)

        return None

    def _infer_operator(self, text: str) -> ComparisonOperator:
        """Infer comparison operator from context."""
        if "以下" in text or "小于" in text or "低于" in text or "不超过" in text:
            return ComparisonOperator.LE
        if "以上" in text or "大于" in text or "超过" in text or "不少于" in text or "不低于" in text:
            return ComparisonOperator.GE
        return ComparisonOperator.GE

    def _infer_variable_name(self, text: str) -> str:
        """Infer variable name from text context using domain config."""
        # Use domain-specific inference mappings
        for pattern, var_name in self._config.variable_inference_mappings:
            if re.search(pattern, text):
                return var_name

        # Fallback: generate a variable name from the text
        return self._text_to_variable_name(text)

    def _extract_boolean_attribute(self, text: str) -> Optional[Tuple[str, str, bool]]:
        """Extract boolean attribute from text using domain config."""
        # Check longer patterns first to avoid partial matches
        sorted_patterns = sorted(
            self._config.boolean_attribute_patterns.items(),
            key=lambda x: -len(x[0]),
        )
        for pattern_str, (var_name, value) in sorted_patterns:
            if re.search(pattern_str, text):
                return (var_name, "BOOL", value)
        return None

    def _parse_condition_part(self, text: str) -> Tuple[Optional[Condition], List[str]]:
        """Parse condition part of a rule."""
        variables = []

        # Check for numeric constraint first (more specific)
        num_constraint = self._extract_numeric_constraint(text)
        if num_constraint:
            var_name, var_type, value, operator = num_constraint
            variables.append(var_name)
            self.extracted_variables[var_name] = {"name": var_name, "type": var_type, "description": text}
            return Condition(subject=var_name, predicate="value", object=value, operator=operator), variables

        # Check for boolean attribute
        bool_attr = self._extract_boolean_attribute(text)
        if bool_attr:
            var_name, var_type, value = bool_attr
            variables.append(var_name)
            self.extracted_variables[var_name] = {"name": var_name, "type": var_type, "description": text}
            return Condition(subject=var_name, predicate="is", object=value, operator=ComparisonOperator.EQ), variables

        # Default: boolean condition
        var_name = self._text_to_variable_name(text)
        variables.append(var_name)
        self.extracted_variables[var_name] = {"name": var_name, "type": "BOOL", "description": text}
        return Condition(subject=var_name, predicate="is", object=True, operator=ComparisonOperator.EQ), variables

    def _parse_conclusion_part(self, text: str) -> Tuple[Conclusion, List[str]]:
        """Parse conclusion part of a rule."""
        variables = []

        # Check for numeric constraint
        num_constraint = self._extract_numeric_constraint(text)
        if num_constraint:
            var_name, var_type, value, operator = num_constraint
            variables.append(var_name)
            self.extracted_variables[var_name] = {"name": var_name, "type": var_type, "description": text}
            return Conclusion(subject=var_name, predicate="value", object=value, operator=operator), variables

        # Check for boolean attribute
        bool_attr = self._extract_boolean_attribute(text)
        if bool_attr:
            var_name, var_type, value = bool_attr
            variables.append(var_name)
            self.extracted_variables[var_name] = {"name": var_name, "type": var_type, "description": text}
            return Conclusion(subject=var_name, predicate="is", object=value, operator=ComparisonOperator.EQ), variables

        # Default: boolean conclusion
        var_name = self._text_to_variable_name(text)
        variables.append(var_name)
        self.extracted_variables[var_name] = {"name": var_name, "type": "BOOL", "description": text}
        return Conclusion(subject=var_name, predicate="is", object=True, operator=None), variables

    def _text_to_variable_name(self, text: str) -> str:
        """Convert text to a valid variable name using domain config mappings."""
        text = re.sub(r"[，。、！？：；""''（）\[\]{}]", "", text).strip()

        # Use domain-specific variable name mappings
        for pattern, var_name in self._config.variable_name_mappings:
            if re.search(pattern, text):
                return var_name

        # Fallback: generate from text by extracting key Chinese/English words
        # Try to extract meaningful noun phrases
        # Remove common filler words
        clean = text
        for filler in ["员工", "公司", "系统", "用户", "的", "了", "着", "过", "是", "在", "有"]:
            clean = clean.replace(filler, "")
        clean = clean.strip()

        # Try to create a readable variable name from remaining text
        # First try: use pinyin-like transliteration of key characters
        # Simplified: just use ascii-safe characters
        ascii_name = re.sub(r"[^a-zA-Z0-9]", "_", clean[:40]).strip("_")
        if not ascii_name:
            # For pure Chinese text, create a hash-based name with prefix
            import hashlib
            text_hash = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
            ascii_name = f"cond_{text_hash}"

        if ascii_name[0].isdigit():
            ascii_name = "var_" + ascii_name

        return ascii_name.lower()

    def _extract_rule_from_sentence(self, sentence: str, source_location: SourceLocation) -> Optional[Rule]:
        """Extract a rule from a single sentence."""
        sentence = sentence.strip()
        if not sentence or len(sentence) < 5:
            return None

        # Priority 1: conditional patterns
        for pattern, rule_type in self._config.conditional_patterns:
            match = pattern.search(sentence)
            if match:
                condition_text = match.group(1).strip()
                conclusion_text = match.group(2).strip()

                condition, cond_vars = self._parse_condition_part(condition_text)
                conclusion, concl_vars = self._parse_conclusion_part(conclusion_text)
                all_vars = list(set(cond_vars + concl_vars))

                return Rule(
                    id=str(uuid.uuid4()),
                    type=RuleType.CONDITIONAL,
                    condition=condition,
                    conclusion=conclusion,
                    source_text=sentence,
                    source_location=source_location,
                    referenced_variables=all_vars,
                )

        # Priority 2: universal patterns
        for pattern, label in self._config.universal_patterns:
            match = pattern.search(sentence)
            if match:
                subject = match.group(1).strip()
                predicate = match.group(2).strip()

                conclusion, concl_vars = self._parse_conclusion_part(predicate)
                # Override conclusion subject with the universal subject
                conclusion = Conclusion(
                    subject=subject,
                    predicate=conclusion.predicate,
                    object=conclusion.object,
                    operator=conclusion.operator,
                )

                return Rule(
                    id=str(uuid.uuid4()),
                    type=RuleType.UNIVERSAL,
                    condition=None,
                    conclusion=conclusion,
                    source_text=sentence,
                    source_location=source_location,
                    referenced_variables=concl_vars,
                )

        # Priority 3: constraint rules (sentences with numeric constraints but no conditional/universal match)
        num_constraint = self._extract_numeric_constraint(sentence)
        if num_constraint:
            var_name, var_type, value, operator = num_constraint
            self.extracted_variables[var_name] = {"name": var_name, "type": var_type, "description": sentence}

            # Extract subject/predicate from the sentence
            subject, predicate = self._extract_subject_predicate(sentence)

            return Rule(
                id=str(uuid.uuid4()),
                type=RuleType.CONSTRAINT,
                condition=None,
                conclusion=Conclusion(
                    subject=subject or sentence,
                    predicate=predicate,
                    object=value,
                    operator=operator,
                ),
                source_text=sentence,
                source_location=source_location,
                referenced_variables=[var_name],
            )

        return None

    def _extract_subject_predicate(self, text: str) -> Tuple[str, str]:
        """Extract subject and predicate from text using simple heuristics."""
        text = text.strip()

        # Chinese splits
        for split in ["是", "为", "有", "能", "可以", "应该", "必须", "需要"]:
            if split in text:
                parts = text.split(split, 1)
                if len(parts) == 2:
                    return (parts[0].strip(), parts[1].strip())

        # English splits
        for split in [" is ", " are ", " has ", " have ", " can ", " should ", " must ", " need "]:
            if split in text.lower():
                idx = text.lower().find(split)
                return (text[:idx].strip(), text[idx + len(split):].strip())

        return ("", text)

    def _extract_rules_from_text(self, text: str, document_id: str, section_index: int) -> Tuple[List[Rule], List[ExtractionWarning]]:
        """Extract rules from a block of text."""
        rules, warnings = [], []
        sentences = re.split(r"[。\n]", text)

        for line_num, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue
            source_location = SourceLocation(document_id=document_id, section_index=section_index, line_number=line_num)
            rule = self._extract_rule_from_sentence(sentence, source_location)
            if rule:
                rules.append(rule)
            else:
                if any(ind in sentence for ind in self._config.rule_indicators):
                    warnings.append(ExtractionWarning(
                        message=f"可能的规则未被识别: {sentence[:60]}...",
                        location=source_location,
                        original_text=sentence,
                    ))
        return rules, warnings

    def extract_rules(self, document: ParsedDocument) -> RuleExtractionResult:
        """Extract rules from a parsed document."""
        self.extracted_variables = {}
        all_rules, all_warnings = [], []
        for section_idx, section in enumerate(document.sections):
            rules, warnings = self._extract_rules_from_text(section.content, document.id, section_idx)
            all_rules.extend(rules)
            all_warnings.extend(warnings)
        return RuleExtractionResult(rules=all_rules, warnings=all_warnings)

    def get_extracted_variables(self) -> Dict[str, dict]:
        return self.extracted_variables

    def validate_rule(self, rule: Rule) -> bool:
        if not rule.conclusion or not rule.conclusion.subject:
            return False
        if rule.type == RuleType.CONDITIONAL and not rule.condition:
            return False
        return True
