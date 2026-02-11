"""
Rule Extractor for SMT Guardrails.

This module provides functionality to extract rules from parsed documents,
identifying conditional rules, universal rules, and constraints with their
conditions and conclusions.
"""

import re
import uuid
from typing import List, Optional, Tuple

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
    
    Identifies and extracts conditional rules, universal rules, and constraints
    from document content, parsing conditions and conclusions.
    """

    # Patterns for conditional rules (Chinese)
    CONDITIONAL_PATTERNS_ZH = [
        # "只有...才能..." pattern
        re.compile(
            r"只有(.+?)才能(.+)",
            re.UNICODE,
        ),
        # "如果...则..." pattern
        re.compile(
            r"如果(.+?)(?:则|那么)(.+)",
            re.UNICODE,
        ),
        # "当...时..." pattern
        re.compile(
            r"当(.+?)时[,，]?\s*(.+)",
            re.UNICODE,
        ),
        # "若...则..." pattern
        re.compile(
            r"若(.+?)(?:则|那么)(.+)",
            re.UNICODE,
        ),
    ]

    # Patterns for conditional rules (English)
    CONDITIONAL_PATTERNS_EN = [
        # "only...can..." pattern
        re.compile(
            r"only\s+(.+?)\s+can\s+(.+)",
            re.IGNORECASE,
        ),
        # "if...then..." pattern
        re.compile(
            r"if\s+(.+?)\s+then\s+(.+)",
            re.IGNORECASE,
        ),
        # "when...then..." pattern
        re.compile(
            r"when\s+(.+?)[,]?\s*(?:then\s+)?(.+)",
            re.IGNORECASE,
        ),
    ]

    # Patterns for numerical constraints
    NUMERICAL_PATTERNS = [
        # Chinese patterns
        (re.compile(r"(\d+(?:\.\d+)?)\s*(?:天|日|年|月|小时|分钟|秒|个|次|元|美元|人民币)?以上"), ComparisonOperator.GT),
        (re.compile(r"(\d+(?:\.\d+)?)\s*(?:天|日|年|月|小时|分钟|秒|个|次|元|美元|人民币)?以下"), ComparisonOperator.LT),
        (re.compile(r"大于等于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GE),
        (re.compile(r"小于等于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LE),
        (re.compile(r"大于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GT),
        (re.compile(r"小于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LT),
        (re.compile(r"等于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.EQ),
        (re.compile(r"不等于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.NE),
        (re.compile(r"至少\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GE),
        (re.compile(r"最多\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LE),
        (re.compile(r"超过\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GT),
        (re.compile(r"不超过\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LE),
        (re.compile(r"不少于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GE),
        (re.compile(r"不多于\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LE),
        # English patterns
        (re.compile(r"greater\s+than\s+or\s+equal\s+to\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.GE),
        (re.compile(r"less\s+than\s+or\s+equal\s+to\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.LE),
        (re.compile(r"greater\s+than\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.GT),
        (re.compile(r"less\s+than\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.LT),
        (re.compile(r"equal\s+to\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.EQ),
        (re.compile(r"not\s+equal\s+to\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.NE),
        (re.compile(r"at\s+least\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.GE),
        (re.compile(r"at\s+most\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.LE),
        (re.compile(r"more\s+than\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.GT),
        (re.compile(r"no\s+more\s+than\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.LE),
        (re.compile(r"no\s+less\s+than\s+(\d+(?:\.\d+)?)", re.IGNORECASE), ComparisonOperator.GE),
        # Symbol patterns
        (re.compile(r">=\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GE),
        (re.compile(r"<=\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LE),
        (re.compile(r">\s*(\d+(?:\.\d+)?)"), ComparisonOperator.GT),
        (re.compile(r"<\s*(\d+(?:\.\d+)?)"), ComparisonOperator.LT),
        (re.compile(r"!=\s*(\d+(?:\.\d+)?)"), ComparisonOperator.NE),
        (re.compile(r"=\s*(\d+(?:\.\d+)?)"), ComparisonOperator.EQ),
    ]

    # Patterns for universal rules
    UNIVERSAL_PATTERNS_ZH = [
        re.compile(r"所有(.+?)(?:都|必须|应该|需要)(.+)", re.UNICODE),
        re.compile(r"每个(.+?)(?:都|必须|应该|需要)(.+)", re.UNICODE),
        re.compile(r"任何(.+?)(?:都|必须|应该|需要)(.+)", re.UNICODE),
    ]

    UNIVERSAL_PATTERNS_EN = [
        re.compile(r"all\s+(.+?)\s+(?:must|should|need\s+to|have\s+to)\s+(.+)", re.IGNORECASE),
        re.compile(r"every\s+(.+?)\s+(?:must|should|need\s+to|have\s+to)\s+(.+)", re.IGNORECASE),
        re.compile(r"any\s+(.+?)\s+(?:must|should|need\s+to|have\s+to)\s+(.+)", re.IGNORECASE),
    ]

    def __init__(self):
        """Initialize the RuleExtractor."""
        pass

    def _parse_numerical_constraint(
        self, text: str
    ) -> Optional[Tuple[float, ComparisonOperator]]:
        """
        Parse numerical constraint from text.
        
        Args:
            text: Text containing potential numerical constraint.
            
        Returns:
            Tuple of (value, operator) if found, None otherwise.
        """
        for pattern, operator in self.NUMERICAL_PATTERNS:
            match = pattern.search(text)
            if match:
                value_str = match.group(1)
                value = float(value_str) if "." in value_str else int(value_str)
                return (value, operator)
        return None

    def _extract_subject_predicate(
        self, text: str
    ) -> Tuple[str, str]:
        """
        Extract subject and predicate from text.
        
        Args:
            text: Text to extract from.
            
        Returns:
            Tuple of (subject, predicate).
        """
        # Simple heuristic: split on common verbs/particles
        text = text.strip()
        
        # Chinese patterns
        zh_splits = ["是", "为", "有", "能", "可以", "应该", "必须", "需要"]
        for split in zh_splits:
            if split in text:
                parts = text.split(split, 1)
                if len(parts) == 2:
                    return (parts[0].strip(), parts[1].strip())
        
        # English patterns
        en_splits = [" is ", " are ", " has ", " have ", " can ", " should ", " must ", " need "]
        for split in en_splits:
            if split in text.lower():
                idx = text.lower().find(split)
                return (text[:idx].strip(), text[idx + len(split):].strip())
        
        # Default: use entire text as predicate
        return ("", text)

    def _create_condition(self, text: str) -> Condition:
        """
        Create a Condition from text.
        
        Args:
            text: Text describing the condition.
            
        Returns:
            Condition object.
        """
        subject, predicate = self._extract_subject_predicate(text)
        
        # Check for numerical constraint
        numerical = self._parse_numerical_constraint(text)
        if numerical:
            value, operator = numerical
            return Condition(
                subject=subject or text,
                predicate=predicate,
                object=value,
                operator=operator,
            )
        
        # Default to equality with the predicate as object
        return Condition(
            subject=subject or text,
            predicate=predicate,
            object=True,
            operator=ComparisonOperator.EQ,
        )

    def _create_conclusion(self, text: str) -> Conclusion:
        """
        Create a Conclusion from text.
        
        Args:
            text: Text describing the conclusion.
            
        Returns:
            Conclusion object.
        """
        subject, predicate = self._extract_subject_predicate(text)
        
        # Check for numerical constraint
        numerical = self._parse_numerical_constraint(text)
        if numerical:
            value, operator = numerical
            return Conclusion(
                subject=subject or text,
                predicate=predicate,
                object=value,
                operator=operator,
            )
        
        # Default conclusion
        return Conclusion(
            subject=subject or text,
            predicate=predicate,
            object=True,
            operator=None,
        )

    def _extract_referenced_variables(self, text: str) -> List[str]:
        """
        Extract potential variable references from text.
        
        Args:
            text: Text to search for variable references.
            
        Returns:
            List of potential variable names.
        """
        variables = []
        
        # Look for snake_case identifiers
        snake_case = re.findall(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b", text)
        variables.extend(snake_case)
        
        # Look for camelCase identifiers
        camel_case = re.findall(r"\b([a-z][a-zA-Z0-9]*[A-Z][a-zA-Z0-9]*)\b", text)
        variables.extend(camel_case)
        
        return list(set(variables))

    def _try_extract_conditional_rule(
        self,
        text: str,
        source_location: SourceLocation,
    ) -> Optional[Rule]:
        """
        Try to extract a conditional rule from text.
        
        Args:
            text: Text to extract from.
            source_location: Location in source document.
            
        Returns:
            Rule if found, None otherwise.
        """
        # Try Chinese patterns
        for pattern in self.CONDITIONAL_PATTERNS_ZH:
            match = pattern.search(text)
            if match:
                condition_text = match.group(1).strip()
                conclusion_text = match.group(2).strip()
                
                return Rule(
                    id=str(uuid.uuid4()),
                    type=RuleType.CONDITIONAL,
                    condition=self._create_condition(condition_text),
                    conclusion=self._create_conclusion(conclusion_text),
                    source_text=text,
                    source_location=source_location,
                    referenced_variables=self._extract_referenced_variables(text),
                )
        
        # Try English patterns
        for pattern in self.CONDITIONAL_PATTERNS_EN:
            match = pattern.search(text)
            if match:
                condition_text = match.group(1).strip()
                conclusion_text = match.group(2).strip()
                
                return Rule(
                    id=str(uuid.uuid4()),
                    type=RuleType.CONDITIONAL,
                    condition=self._create_condition(condition_text),
                    conclusion=self._create_conclusion(conclusion_text),
                    source_text=text,
                    source_location=source_location,
                    referenced_variables=self._extract_referenced_variables(text),
                )
        
        return None

    def _try_extract_universal_rule(
        self,
        text: str,
        source_location: SourceLocation,
    ) -> Optional[Rule]:
        """
        Try to extract a universal rule from text.
        
        Args:
            text: Text to extract from.
            source_location: Location in source document.
            
        Returns:
            Rule if found, None otherwise.
        """
        # Try Chinese patterns
        for pattern in self.UNIVERSAL_PATTERNS_ZH:
            match = pattern.search(text)
            if match:
                subject = match.group(1).strip()
                predicate = match.group(2).strip()
                
                return Rule(
                    id=str(uuid.uuid4()),
                    type=RuleType.UNIVERSAL,
                    condition=None,
                    conclusion=Conclusion(
                        subject=subject,
                        predicate=predicate,
                        object=True,
                        operator=None,
                    ),
                    source_text=text,
                    source_location=source_location,
                    referenced_variables=self._extract_referenced_variables(text),
                )
        
        # Try English patterns
        for pattern in self.UNIVERSAL_PATTERNS_EN:
            match = pattern.search(text)
            if match:
                subject = match.group(1).strip()
                predicate = match.group(2).strip()
                
                return Rule(
                    id=str(uuid.uuid4()),
                    type=RuleType.UNIVERSAL,
                    condition=None,
                    conclusion=Conclusion(
                        subject=subject,
                        predicate=predicate,
                        object=True,
                        operator=None,
                    ),
                    source_text=text,
                    source_location=source_location,
                    referenced_variables=self._extract_referenced_variables(text),
                )
        
        return None

    def _try_extract_constraint_rule(
        self,
        text: str,
        source_location: SourceLocation,
    ) -> Optional[Rule]:
        """
        Try to extract a constraint rule from text.
        
        Args:
            text: Text to extract from.
            source_location: Location in source document.
            
        Returns:
            Rule if found, None otherwise.
        """
        # Check if text contains numerical constraint
        numerical = self._parse_numerical_constraint(text)
        if numerical:
            value, operator = numerical
            subject, predicate = self._extract_subject_predicate(text)
            
            return Rule(
                id=str(uuid.uuid4()),
                type=RuleType.CONSTRAINT,
                condition=None,
                conclusion=Conclusion(
                    subject=subject or text,
                    predicate=predicate,
                    object=value,
                    operator=operator,
                ),
                source_text=text,
                source_location=source_location,
                referenced_variables=self._extract_referenced_variables(text),
            )
        
        return None

    def _extract_rules_from_text(
        self,
        text: str,
        document_id: str,
        section_index: int,
    ) -> Tuple[List[Rule], List[ExtractionWarning]]:
        """
        Extract rules from a block of text.
        
        Args:
            text: Text to extract rules from.
            document_id: ID of the source document.
            section_index: Index of the section in the document.
            
        Returns:
            Tuple of (rules, warnings).
        """
        rules: List[Rule] = []
        warnings: List[ExtractionWarning] = []
        
        # Split text into sentences/lines
        lines = re.split(r"[。\n]", text)
        
        for line_num, line in enumerate(lines):
            line = line.strip()
            if not line:
                continue
            
            source_location = SourceLocation(
                document_id=document_id,
                section_index=section_index,
                line_number=line_num,
            )
            
            # Try to extract different types of rules
            rule = self._try_extract_conditional_rule(line, source_location)
            if rule:
                rules.append(rule)
                continue
            
            rule = self._try_extract_universal_rule(line, source_location)
            if rule:
                rules.append(rule)
                continue
            
            rule = self._try_extract_constraint_rule(line, source_location)
            if rule:
                rules.append(rule)
                continue
            
            # If line looks like it might be a rule but wasn't recognized
            rule_indicators = [
                "只有", "如果", "当", "若", "必须", "应该", "需要",
                "only", "if", "when", "must", "should", "need",
                ">=", "<=", ">", "<", "=",
            ]
            if any(indicator in line.lower() for indicator in rule_indicators):
                warnings.append(
                    ExtractionWarning(
                        message=f"Potential rule not recognized: {line[:50]}...",
                        location=source_location,
                        original_text=line,
                    )
                )
        
        return rules, warnings

    def extract_rules(self, document: ParsedDocument) -> RuleExtractionResult:
        """
        Extract rules from a parsed document.
        
        Args:
            document: The parsed document to extract rules from.
            
        Returns:
            RuleExtractionResult containing extracted rules and warnings.
        """
        all_rules: List[Rule] = []
        all_warnings: List[ExtractionWarning] = []
        
        # Process each section
        for section_idx, section in enumerate(document.sections):
            rules, warnings = self._extract_rules_from_text(
                section.content,
                document.id,
                section_idx,
            )
            all_rules.extend(rules)
            all_warnings.extend(warnings)
        
        return RuleExtractionResult(
            rules=all_rules,
            warnings=all_warnings,
        )

    def validate_rule(self, rule: Rule) -> bool:
        """
        Validate that a rule is complete and well-formed.
        
        Args:
            rule: The rule to validate.
            
        Returns:
            True if the rule is valid, False otherwise.
        """
        # Must have a conclusion
        if not rule.conclusion:
            return False
        
        # Conclusion must have subject or predicate
        if not rule.conclusion.subject and not rule.conclusion.predicate:
            return False
        
        # If conditional, must have a condition
        if rule.type == RuleType.CONDITIONAL and not rule.condition:
            return False
        
        # If has condition, condition must be valid
        if rule.condition:
            if not rule.condition.subject and not rule.condition.predicate:
                return False
        
        return True
