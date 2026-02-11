"""
Variable Extractor for SMT Guardrails.

This module provides functionality to extract variable definitions from parsed documents,
supporting BOOL, INT, NUMBER, and ENUM types with translation hints.
"""

import re
import uuid
from typing import List, Optional, Tuple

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
    
    Identifies and extracts variable definitions including name, type,
    description, enum options, and translation hints.
    """

    # Patterns for variable definitions (Chinese)
    VARIABLE_PATTERNS_ZH = [
        # "变量名: 描述，类型为XXX" pattern
        re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_]*)\s*[:：]\s*(.+?)(?:[,，]\s*类型(?:为|是)\s*(BOOL|INT|NUMBER|ENUM|布尔|整数|数值|枚举))?(?:[,，]|$)",
            re.UNICODE | re.IGNORECASE,
        ),
        # "变量名 - 描述" pattern
        re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_]*)\s*[-–—]\s*(.+?)(?:[,，]|$)",
            re.UNICODE,
        ),
    ]

    # Patterns for variable definitions (English)
    VARIABLE_PATTERNS_EN = [
        # "variable_name: description, type is XXX" pattern
        re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*(.+?)(?:,\s*type\s+(?:is\s+)?(BOOL|INT|NUMBER|ENUM))?(?:,|$)",
            re.IGNORECASE,
        ),
        # "variable_name - description" pattern
        re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_]*)\s*-\s*(.+?)(?:,|$)",
            re.IGNORECASE,
        ),
    ]

    # Patterns for enum options (Chinese)
    ENUM_PATTERNS_ZH = [
        # "枚举值包括：A、B、C" or "选项：A、B、C"
        re.compile(
            r"(?:枚举值|选项|可选值)(?:包括|有|为)?[：:]\s*(.+?)(?:[。\n]|$)",
            re.UNICODE,
        ),
        # "可以是A、B或C"
        re.compile(
            r"可以是\s*(.+?)(?:[。\n]|$)",
            re.UNICODE,
        ),
    ]

    # Patterns for enum options (English)
    ENUM_PATTERNS_EN = [
        # "options: A, B, C" or "values: A, B, C"
        re.compile(
            r"(?:options|values|choices)\s*(?:include|are|:)\s*(.+?)(?:\.|$)",
            re.IGNORECASE,
        ),
        # "can be A, B, or C"
        re.compile(
            r"can\s+be\s+(.+?)(?:\.|$)",
            re.IGNORECASE,
        ),
    ]

    # Patterns for translation hints (Chinese)
    HINT_PATTERNS_ZH = [
        # "当用户输入'X'时设置为Y"
        re.compile(
            r"当(?:用户)?输入['\"]?(.+?)['\"]?时[,，]?\s*设置为(.+?)(?:[。;；]|$)",
            re.UNICODE,
        ),
        # "输入'X'表示Y"
        re.compile(
            r"输入['\"]?(.+?)['\"]?表示(.+?)(?:[。;；]|$)",
            re.UNICODE,
        ),
    ]

    # Patterns for translation hints (English)
    HINT_PATTERNS_EN = [
        # "when user inputs 'X', set to Y"
        re.compile(
            r"when\s+(?:user\s+)?(?:inputs?|enters?|types?)\s+['\"]?(.+?)['\"]?[,]?\s*set\s+(?:to\s+)?(.+?)(?:\.|;|$)",
            re.IGNORECASE,
        ),
        # "input 'X' means Y"
        re.compile(
            r"input\s+['\"]?(.+?)['\"]?\s+means?\s+(.+?)(?:\.|;|$)",
            re.IGNORECASE,
        ),
    ]

    # Type mapping from Chinese to VariableType
    TYPE_MAPPING_ZH = {
        "布尔": VariableType.BOOL,
        "整数": VariableType.INT,
        "数值": VariableType.NUMBER,
        "枚举": VariableType.ENUM,
    }

    def __init__(self):
        """Initialize the VariableExtractor."""
        pass

    def _normalize_type(self, type_str: Optional[str]) -> Optional[VariableType]:
        """
        Normalize type string to VariableType.
        
        Args:
            type_str: Type string to normalize.
            
        Returns:
            VariableType if recognized, None otherwise.
        """
        if not type_str:
            return None
        
        type_str = type_str.strip().upper()
        
        # Direct match
        if type_str in ["BOOL", "BOOLEAN"]:
            return VariableType.BOOL
        if type_str in ["INT", "INTEGER"]:
            return VariableType.INT
        if type_str in ["NUMBER", "FLOAT", "DECIMAL"]:
            return VariableType.NUMBER
        if type_str in ["ENUM", "ENUMERATION"]:
            return VariableType.ENUM
        
        # Chinese mapping
        type_lower = type_str.lower()
        if type_lower in self.TYPE_MAPPING_ZH:
            return self.TYPE_MAPPING_ZH[type_lower]
        
        return None

    def _infer_type_from_description(self, description: str) -> VariableType:
        """
        Infer variable type from description.
        
        Args:
            description: Variable description.
            
        Returns:
            Inferred VariableType.
        """
        desc_lower = description.lower()
        
        # Check for enum indicators
        enum_indicators = [
            "枚举", "选项", "可选", "包括", "其中之一",
            "enum", "option", "choice", "one of", "either",
        ]
        if any(ind in desc_lower for ind in enum_indicators):
            return VariableType.ENUM
        
        # Check for boolean indicators
        bool_indicators = [
            "是否", "布尔", "true", "false", "yes", "no",
            "boolean", "是/否", "真/假",
        ]
        if any(ind in desc_lower for ind in bool_indicators):
            return VariableType.BOOL
        
        # Check for integer indicators
        int_indicators = [
            "整数", "个数", "数量", "次数", "天数", "年数",
            "integer", "count", "number of", "days", "years",
        ]
        if any(ind in desc_lower for ind in int_indicators):
            return VariableType.INT
        
        # Check for number indicators
        number_indicators = [
            "数值", "金额", "价格", "比例", "百分比",
            "decimal", "amount", "price", "ratio", "percentage",
        ]
        if any(ind in desc_lower for ind in number_indicators):
            return VariableType.NUMBER
        
        # Default to BOOL for simple descriptions
        return VariableType.BOOL

    def _extract_enum_options(self, text: str) -> List[EnumOption]:
        """
        Extract enum options from text.
        
        Args:
            text: Text containing enum options.
            
        Returns:
            List of EnumOption objects.
        """
        options: List[EnumOption] = []
        
        # Try Chinese patterns
        for pattern in self.ENUM_PATTERNS_ZH:
            match = pattern.search(text)
            if match:
                options_text = match.group(1)
                # Split by Chinese/English separators
                option_values = re.split(r"[、,，/或|]", options_text)
                for val in option_values:
                    val = val.strip()
                    if val:
                        options.append(EnumOption(value=val))
                if options:
                    return options
        
        # Try English patterns
        for pattern in self.ENUM_PATTERNS_EN:
            match = pattern.search(text)
            if match:
                options_text = match.group(1)
                # Split by separators
                option_values = re.split(r"[,/|]|\s+or\s+|\s+and\s+", options_text)
                for val in option_values:
                    val = val.strip()
                    if val:
                        options.append(EnumOption(value=val))
                if options:
                    return options
        
        # Fallback: look for quoted values
        quoted = re.findall(r"['\"]([^'\"]+)['\"]", text)
        for val in quoted:
            options.append(EnumOption(value=val))
        
        return options

    def _extract_translation_hints(self, text: str) -> List[str]:
        """
        Extract translation hints from text.
        
        Args:
            text: Text containing translation hints.
            
        Returns:
            List of translation hint strings.
        """
        hints: List[str] = []
        
        # Try Chinese patterns
        for pattern in self.HINT_PATTERNS_ZH:
            matches = pattern.findall(text)
            for match in matches:
                if isinstance(match, tuple) and len(match) >= 2:
                    hint = f"输入'{match[0]}'时设置为{match[1]}"
                    hints.append(hint)
        
        # Try English patterns
        for pattern in self.HINT_PATTERNS_EN:
            matches = pattern.findall(text)
            for match in matches:
                if isinstance(match, tuple) and len(match) >= 2:
                    hint = f"When input is '{match[0]}', set to {match[1]}"
                    hints.append(hint)
        
        return hints

    def _try_extract_variable(
        self,
        text: str,
        source_location: SourceLocation,
    ) -> Optional[Variable]:
        """
        Try to extract a variable definition from text.
        
        Args:
            text: Text to extract from.
            source_location: Location in source document.
            
        Returns:
            Variable if found, None otherwise.
        """
        best_match = None
        best_type_str = None
        best_name = None
        best_description = None
        
        # Try Chinese patterns
        for pattern in self.VARIABLE_PATTERNS_ZH:
            match = pattern.search(text)
            if match:
                name = match.group(1).strip()
                description = match.group(2).strip()
                type_str = match.group(3) if len(match.groups()) >= 3 else None
                
                # If we found a type, this is a good match
                if type_str:
                    best_match = match
                    best_type_str = type_str
                    best_name = name
                    best_description = description
                    break
                # Otherwise, save as fallback if no better match found
                elif best_match is None:
                    best_match = match
                    best_type_str = type_str
                    best_name = name
                    best_description = description
        
        # Try English patterns (may find explicit type that Chinese pattern missed)
        for pattern in self.VARIABLE_PATTERNS_EN:
            match = pattern.search(text)
            if match:
                name = match.group(1).strip()
                description = match.group(2).strip()
                type_str = match.group(3) if len(match.groups()) >= 3 else None
                
                # If we found a type and didn't have one before, use this match
                if type_str and not best_type_str:
                    best_match = match
                    best_type_str = type_str
                    best_name = name
                    best_description = description
                    break
                # If no match yet, save as fallback
                elif best_match is None:
                    best_match = match
                    best_type_str = type_str
                    best_name = name
                    best_description = description
        
        # If we found a match, create the variable
        if best_match and best_name and best_description:
            var_type = self._normalize_type(best_type_str)
            
            # Try to extract enum options first - if found, it's an ENUM type
            enum_options = self._extract_enum_options(text)
            if enum_options:
                var_type = VariableType.ENUM
            elif not var_type:
                var_type = self._infer_type_from_description(best_description)
            
            # Extract translation hints
            hints = self._extract_translation_hints(text)
            
            return Variable(
                id=str(uuid.uuid4()),
                name=best_name,
                type=var_type,
                description=best_description,
                enum_options=enum_options if enum_options else None,
                source_text=text,
                source_location=source_location,
                translation_hints=hints if hints else None,
            )
        
        return None

    def _extract_variables_from_text(
        self,
        text: str,
        document_id: str,
        section_index: int,
    ) -> Tuple[List[Variable], List[ExtractionWarning]]:
        """
        Extract variables from a block of text.
        
        Args:
            text: Text to extract variables from.
            document_id: ID of the source document.
            section_index: Index of the section in the document.
            
        Returns:
            Tuple of (variables, warnings).
        """
        variables: List[Variable] = []
        warnings: List[ExtractionWarning] = []
        
        # Split text into lines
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
            
            variable = self._try_extract_variable(line, source_location)
            if variable:
                variables.append(variable)
                continue
            
            # Check if line looks like a variable definition but wasn't recognized
            var_indicators = [
                "变量", "类型", "枚举", "布尔", "整数", "数值",
                "variable", "type", "enum", "bool", "int", "number",
            ]
            if any(ind in line.lower() for ind in var_indicators):
                # Check if it contains a potential variable name pattern
                if re.search(r"[a-zA-Z_][a-zA-Z0-9_]*\s*[:：-]", line):
                    warnings.append(
                        ExtractionWarning(
                            message=f"Potential variable definition not recognized: {line[:50]}...",
                            location=source_location,
                            original_text=line,
                        )
                    )
        
        return variables, warnings

    def extract_variables(self, document: ParsedDocument) -> VariableExtractionResult:
        """
        Extract variable definitions from a parsed document.
        
        Args:
            document: The parsed document to extract variables from.
            
        Returns:
            VariableExtractionResult containing extracted variables and warnings.
        """
        all_variables: List[Variable] = []
        all_warnings: List[ExtractionWarning] = []
        
        # Process each section
        for section_idx, section in enumerate(document.sections):
            variables, warnings = self._extract_variables_from_text(
                section.content,
                document.id,
                section_idx,
            )
            all_variables.extend(variables)
            all_warnings.extend(warnings)
        
        return VariableExtractionResult(
            variables=all_variables,
            warnings=all_warnings,
        )

    def validate_variable(self, variable: Variable) -> bool:
        """
        Validate that a variable definition is complete and well-formed.
        
        Args:
            variable: The variable to validate.
            
        Returns:
            True if the variable is valid, False otherwise.
        """
        # Must have a name
        if not variable.name:
            return False
        
        # Name must be a valid identifier
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", variable.name):
            return False
        
        # Must have a type
        if not variable.type:
            return False
        
        # Type must be valid
        if variable.type not in VariableType:
            return False
        
        # Must have a description
        if not variable.description:
            return False
        
        # If ENUM, must have options
        if variable.type == VariableType.ENUM:
            if not variable.enum_options or len(variable.enum_options) == 0:
                return False
        
        return True

    def validate_enum_options(self, variable: Variable) -> bool:
        """
        Validate that enum options are valid for an ENUM type variable.
        
        Args:
            variable: The variable to validate.
            
        Returns:
            True if enum options are valid, False otherwise.
        """
        # Only validate ENUM types
        if variable.type != VariableType.ENUM:
            return True
        
        # Must have options
        if not variable.enum_options:
            return False
        
        # Must have at least one option
        if len(variable.enum_options) == 0:
            return False
        
        # Each option must have a value
        for option in variable.enum_options:
            if not option.value:
                return False
        
        # Options must be unique
        values = [opt.value for opt in variable.enum_options]
        if len(values) != len(set(values)):
            return False
        
        return True
