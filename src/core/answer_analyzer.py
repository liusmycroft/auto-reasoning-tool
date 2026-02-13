"""
Answer Analyzer for SMT Guardrails.

This module provides functionality to analyze LLM answers, match them against
variable definitions, generate variable assignments with confidence scores,
and convert assignments to SMT-LIB assertions.
"""

import logging
import re
import uuid
from typing import Dict, List, Optional, Tuple, Union

# Configure logger for this module
logger = logging.getLogger(__name__)

from src.core.models import (
    AnalysisResult,
    ComparisonOperator,
    EnumOption,
    Variable,
    VariableAssignment,
    VariableType,
)


class AnswerAnalyzerError(Exception):
    """Exception raised for answer analyzer errors."""
    pass


class AnswerAnalyzer:
    """
    Analyzer for LLM answers.
    
    Parses LLM answers, matches statements against variable definitions,
    generates variable assignments with confidence scores, and converts
    assignments to SMT-LIB assertions.
    """

    # Patterns for extracting statements from answers (Chinese)
    STATEMENT_PATTERNS_ZH = [
        # "X是Y" pattern
        re.compile(r"([^，。；\n]+?)(?:是|为|等于)\s*([^，。；\n]+)", re.UNICODE),
        # "X有Y" pattern
        re.compile(r"([^，。；\n]+?)(?:有|拥有|具有)\s*([^，。；\n]+)", re.UNICODE),
        # "X的值是Y" pattern
        re.compile(r"([^，。；\n]+?)的(?:值|数值|数量)(?:是|为)\s*([^，。；\n]+)", re.UNICODE),
    ]

    # Patterns for extracting statements from answers (English)
    STATEMENT_PATTERNS_EN = [
        # "X is Y" pattern
        re.compile(r"([^,.\n]+?)\s+(?:is|are|equals?)\s+([^,.\n]+)", re.IGNORECASE),
        # "X has Y" pattern
        re.compile(r"([^,.\n]+?)\s+(?:has|have|had)\s+([^,.\n]+)", re.IGNORECASE),
        # "the X is Y" pattern
        re.compile(r"the\s+([^,.\n]+?)\s+(?:is|are)\s+([^,.\n]+)", re.IGNORECASE),
    ]

    # Patterns for extracting numeric values
    NUMBER_PATTERNS = [
        # Integer with optional sign
        re.compile(r"[-+]?\d+(?!\.\d)"),
        # Decimal number
        re.compile(r"[-+]?\d+\.\d+"),
        # Number with Chinese units
        re.compile(r"(\d+(?:\.\d+)?)\s*(?:天|年|个|次|元|%|百分比)", re.UNICODE),
    ]

    # Boolean value mappings (Chinese)
    BOOL_TRUE_ZH = ["是", "对", "真", "正确", "有", "可以", "能", "允许", "同意", "确认"]
    BOOL_FALSE_ZH = ["否", "不是", "错", "假", "错误", "没有", "不可以", "不能", "不允许", "不同意", "拒绝"]

    # Boolean value mappings (English)
    BOOL_TRUE_EN = ["yes", "true", "correct", "right", "allowed", "permitted", "can", "has", "is"]
    BOOL_FALSE_EN = ["no", "false", "incorrect", "wrong", "not allowed", "forbidden", "cannot", "hasn't", "isn't"]

    def __init__(self):
        """Initialize the AnswerAnalyzer."""
        pass

    def _sanitize_name(self, name: str) -> str:
        """
        Sanitize a name for use in SMT-LIB.
        
        Args:
            name: The name to sanitize.
            
        Returns:
            Sanitized name safe for SMT-LIB.
        """
        sanitized = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        if sanitized and sanitized[0].isdigit():
            sanitized = "_" + sanitized
        if not sanitized:
            sanitized = "_var"
        return sanitized

    def _extract_number(self, text: str) -> Optional[Union[int, float]]:
        """
        Extract a numeric value from text.
        
        Args:
            text: Text to extract number from.
            
        Returns:
            Extracted number or None if not found.
        """
        text = text.strip()
        
        # Try to extract decimal first
        decimal_match = re.search(r"[-+]?\d+\.\d+", text)
        if decimal_match:
            return float(decimal_match.group())
        
        # Try to extract integer
        int_match = re.search(r"[-+]?\d+", text)
        if int_match:
            return int(int_match.group())
        
        return None

    def _normalize_text(self, text: str) -> str:
        """
        Normalize text for matching.
        
        Args:
            text: Text to normalize.
            
        Returns:
            Normalized text.
        """
        # Convert to lowercase
        text = text.lower()
        # Remove extra whitespace
        text = re.sub(r"\s+", " ", text).strip()
        # Remove common punctuation
        text = re.sub(r"[，。；：！？,.;:!?]", "", text)
        return text

    def _calculate_similarity(self, text1: str, text2: str) -> float:
        """
        Calculate similarity between two texts.
        
        Uses a simple character-based similarity metric.
        
        Args:
            text1: First text.
            text2: Second text.
            
        Returns:
            Similarity score between 0.0 and 1.0.
        """
        t1 = self._normalize_text(text1)
        t2 = self._normalize_text(text2)
        
        if not t1 or not t2:
            return 0.0
        
        # Check for exact match
        if t1 == t2:
            return 1.0
        
        # Check for containment
        if t1 in t2 or t2 in t1:
            shorter = min(len(t1), len(t2))
            longer = max(len(t1), len(t2))
            return shorter / longer
        
        # Character-based similarity (Jaccard-like)
        set1 = set(t1)
        set2 = set(t2)
        intersection = len(set1 & set2)
        union = len(set1 | set2)
        
        if union == 0:
            return 0.0
        
        return intersection / union

    def _match_bool_value(self, text: str) -> Optional[Tuple[bool, float]]:
        """
        Match text to a boolean value.
        
        Args:
            text: Text to match.
            
        Returns:
            Tuple of (value, confidence) or None if no match.
        """
        text_lower = text.lower().strip()
        text_normalized = self._normalize_text(text)
        
        # Check Chinese true values
        for true_val in self.BOOL_TRUE_ZH:
            if true_val in text_normalized:
                return (True, 0.9)
        
        # Check Chinese false values
        for false_val in self.BOOL_FALSE_ZH:
            if false_val in text_normalized:
                return (False, 0.9)
        
        # Check English true values
        for true_val in self.BOOL_TRUE_EN:
            if true_val in text_lower.split():
                return (True, 0.9)
        
        # Check English false values
        for false_val in self.BOOL_FALSE_EN:
            if false_val in text_lower:
                return (False, 0.9)
        
        return None

    def _match_enum_value(
        self,
        text: str,
        enum_options: List[EnumOption],
    ) -> Optional[Tuple[str, float]]:
        """
        Match text to an enum option.
        
        Args:
            text: Text to match.
            enum_options: Available enum options.
            
        Returns:
            Tuple of (value, confidence) or None if no match.
        """
        text_normalized = self._normalize_text(text)
        
        best_match = None
        best_confidence = 0.0
        
        for option in enum_options:
            option_normalized = self._normalize_text(option.value)
            
            # Exact match
            if option_normalized == text_normalized:
                return (option.value, 1.0)
            
            # Containment match
            if option_normalized in text_normalized or text_normalized in option_normalized:
                confidence = min(len(option_normalized), len(text_normalized)) / max(len(option_normalized), len(text_normalized))
                confidence = max(confidence, 0.7)  # Minimum confidence for containment
                if confidence > best_confidence:
                    best_match = option.value
                    best_confidence = confidence
            
            # Similarity match
            similarity = self._calculate_similarity(text, option.value)
            if similarity > 0.5 and similarity > best_confidence:
                best_match = option.value
                best_confidence = similarity
            
            # Also check description if available
            if option.description:
                desc_similarity = self._calculate_similarity(text, option.description)
                if desc_similarity > 0.5 and desc_similarity > best_confidence:
                    best_match = option.value
                    best_confidence = desc_similarity
        
        if best_match and best_confidence > 0.5:
            return (best_match, best_confidence)
        
        return None

    def match_variable_value(
        self,
        text: str,
        variable: Variable,
    ) -> Optional[Dict[str, Union[str, int, float, bool]]]:
        """
        Match text to a variable value based on variable definition.
        
        Uses variable description and translation hints to match
        natural language text to appropriate values.
        
        Args:
            text: Text to match.
            variable: Variable definition to match against.
            
        Returns:
            Dict with 'value' and 'confidence' keys, or None if no match.
        """
        if not text or not text.strip():
            return None
        
        text = text.strip()
        
        # Check translation hints first
        if variable.translation_hints:
            for hint in variable.translation_hints:
                # Parse hint patterns like "输入'X'时设置为Y" or "When input is 'X', set to Y"
                zh_match = re.search(r"输入['\"]?(.+?)['\"]?时.*?设置为(.+?)$", hint, re.UNICODE)
                en_match = re.search(r"input.*?['\"]?(.+?)['\"]?.*?set\s+(?:to\s+)?(.+?)$", hint, re.IGNORECASE)
                
                match = zh_match or en_match
                if match:
                    input_pattern = match.group(1).strip()
                    output_value = match.group(2).strip()
                    
                    if input_pattern.lower() in text.lower() or self._calculate_similarity(text, input_pattern) > 0.7:
                        # Parse the output value based on variable type
                        if variable.type == VariableType.BOOL:
                            if output_value.lower() in ["true", "真", "是"]:
                                return {"value": True, "confidence": 0.95}
                            elif output_value.lower() in ["false", "假", "否"]:
                                return {"value": False, "confidence": 0.95}
                        elif variable.type == VariableType.INT:
                            num = self._extract_number(output_value)
                            if num is not None:
                                return {"value": int(num), "confidence": 0.95}
                        elif variable.type == VariableType.NUMBER:
                            num = self._extract_number(output_value)
                            if num is not None:
                                return {"value": float(num), "confidence": 0.95}
                        elif variable.type == VariableType.ENUM:
                            return {"value": output_value, "confidence": 0.95}
        
        # Match based on variable type
        if variable.type == VariableType.BOOL:
            result = self._match_bool_value(text)
            if result:
                return {"value": result[0], "confidence": result[1]}
        
        elif variable.type == VariableType.INT:
            num = self._extract_number(text)
            if num is not None:
                return {"value": int(num), "confidence": 0.85}
        
        elif variable.type == VariableType.NUMBER:
            num = self._extract_number(text)
            if num is not None:
                return {"value": float(num), "confidence": 0.85}
        
        elif variable.type == VariableType.ENUM:
            if variable.enum_options:
                result = self._match_enum_value(text, variable.enum_options)
                if result:
                    return {"value": result[0], "confidence": result[1]}
        
        return None

    # Keyword mappings for variable detection
    VARIABLE_KEYWORDS = {
        "is_formal_employee": ["正式员工", "正式", "formal employee", "formal"],
        "is_formal": ["正式", "formal"],
        "is_temporary_employee": ["临时员工", "临时", "temporary employee", "temporary"],
        "is_temporary": ["临时", "temporary"],
        "is_fulltime": ["全职", "fulltime", "full-time"],
        "is_parttime": ["兼职", "parttime", "part-time"],
        "vacation_days": ["休假", "假期", "年假", "vacation", "leave", "天"],
        "age": ["年龄", "岁", "age", "years old"],
        "work_years": ["工龄", "工作年限", "work years", "experience"],
        "salary": ["薪资", "工资", "薪水", "salary", "wage"],
        "must_retire": ["退休", "retire"],
        "can_take_vacation": ["休假", "享受假期", "take vacation", "take leave"],
    }

    def _find_variable_mentions(
        self,
        text: str,
        variables: List[Variable],
    ) -> List[Tuple[Variable, str, int, int]]:
        """
        Find mentions of variables in text.
        
        Args:
            text: Text to search.
            variables: Variables to look for.
            
        Returns:
            List of (variable, matched_text, start_pos, end_pos) tuples.
        """
        mentions = []
        text_lower = text.lower()
        
        for var in variables:
            # Check for known keywords first
            if var.name in self.VARIABLE_KEYWORDS:
                for keyword in self.VARIABLE_KEYWORDS[var.name]:
                    keyword_lower = keyword.lower()
                    idx = text_lower.find(keyword_lower)
                    if idx >= 0:
                        mentions.append((var, keyword, idx, idx + len(keyword)))
            
            # Check for variable name mention
            var_name_lower = var.name.lower()
            var_name_pattern = re.compile(
                r"\b" + re.escape(var_name_lower).replace("_", r"[\s_]?") + r"\b",
                re.IGNORECASE,
            )
            
            for match in var_name_pattern.finditer(text_lower):
                if not any(m[0] == var and abs(m[2] - match.start()) < 5 for m in mentions):
                    mentions.append((var, match.group(), match.start(), match.end()))
            
            # Check for description keywords
            desc_words = self._normalize_text(var.description).split()
            for word in desc_words:
                if len(word) > 2:  # Skip short words
                    word_pattern = re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE | re.UNICODE)
                    for match in word_pattern.finditer(text_lower):
                        # Avoid duplicates
                        if not any(m[0] == var and abs(m[2] - match.start()) < 5 for m in mentions):
                            mentions.append((var, match.group(), match.start(), match.end()))
        
        return mentions

    def _extract_value_context(self, text: str, position: int, window: int = 50) -> str:
        """
        Extract context around a position in text.
        
        Args:
            text: Full text.
            position: Position to extract context around.
            window: Number of characters on each side.
            
        Returns:
            Context string.
        """
        start = max(0, position - window)
        end = min(len(text), position + window)
        return text[start:end]

    def _generate_assignment(
        self,
        variable: Variable,
        value: Union[str, int, float, bool],
        confidence: float,
        source_text: str,
    ) -> VariableAssignment:
        """
        Generate a variable assignment.
        
        Args:
            variable: The variable being assigned.
            value: The assigned value.
            confidence: Confidence score.
            source_text: Source text for the assignment.
            
        Returns:
            VariableAssignment object.
        """
        # Generate explanation based on variable type
        if variable.type == VariableType.BOOL:
            explanation = f"Matched boolean value '{value}' for variable '{variable.name}'"
        elif variable.type == VariableType.INT:
            explanation = f"Extracted integer value {value} for variable '{variable.name}'"
        elif variable.type == VariableType.NUMBER:
            explanation = f"Extracted numeric value {value} for variable '{variable.name}'"
        elif variable.type == VariableType.ENUM:
            explanation = f"Matched enum value '{value}' for variable '{variable.name}'"
        else:
            explanation = f"Assigned value '{value}' to variable '{variable.name}'"
        
        return VariableAssignment(
            variable_id=variable.id,
            variable_name=variable.name,
            value=value,
            confidence=confidence,
            source_text=source_text[:200] if len(source_text) > 200 else source_text,
            explanation=explanation,
        )

    def convert_assignment(
        self,
        assignment: VariableAssignment,
        variable: Variable,
    ) -> str:
        """
        Convert a variable assignment to SMT-LIB assertion.
        
        Args:
            assignment: The variable assignment.
            variable: The variable definition.
            
        Returns:
            SMT-LIB assertion string.
        """
        var_name = self._sanitize_name(assignment.variable_name)
        value = assignment.value
        
        if variable.type == VariableType.BOOL:
            smt_value = "true" if value else "false"
            return f"(assert (= {var_name} {smt_value}))"
        
        elif variable.type == VariableType.INT:
            int_value = int(value)
            if int_value < 0:
                return f"(assert (= {var_name} (- {abs(int_value)})))"
            return f"(assert (= {var_name} {int_value}))"
        
        elif variable.type == VariableType.NUMBER:
            float_value = float(value)
            if float_value < 0:
                return f"(assert (= {var_name} (- {abs(float_value)})))"
            # Format as decimal for Real sort
            if float_value == int(float_value):
                return f"(assert (= {var_name} {int(float_value)}.0))"
            return f"(assert (= {var_name} {float_value}))"
        
        elif variable.type == VariableType.ENUM:
            enum_value = self._sanitize_name(str(value))
            return f"(assert (= {var_name} {enum_value}))"
        
        else:
            # Default: treat as string/symbol
            return f"(assert (= {var_name} {self._sanitize_name(str(value))}))"

    def analyze(
        self,
        answer: str,
        variables: List[Variable],
    ) -> AnalysisResult:
        """
        Analyze an LLM answer and generate variable assignments.
        
        Parses the answer, matches statements against variable definitions,
        and generates assignments with confidence scores.
        
        Args:
            answer: The LLM answer to analyze.
            variables: List of variable definitions.
            
        Returns:
            AnalysisResult containing assignments, SMT assertions, and metadata.
            
        Raises:
            AnswerAnalyzerError: If answer is empty.
        """
        logger.debug(f"Starting answer analysis: answer_length={len(answer)}, variables_count={len(variables)}")
        
        # Validate input
        if not answer or not answer.strip():
            logger.error("Answer content is empty")
            raise AnswerAnalyzerError("Answer content cannot be empty")
        
        answer = answer.strip()
        assignments: List[VariableAssignment] = []
        smt_assertions: List[str] = []
        unrecognized_parts: List[str] = []
        assigned_variables: set = set()
        
        # If no variables provided, return empty result
        if not variables:
            logger.warning("No variables provided for analysis - returning empty result")
            return AnalysisResult(
                assignments=[],
                smt_assertions=[],
                unrecognized_parts=[answer],
                overall_confidence=0.0,
            )
        
        # Log variable definitions for debugging
        for var in variables:
            logger.debug(f"Variable definition: name={var.name}, type={var.type.value}, description='{var.description[:50]}...'")
        
        # Find variable mentions in the answer
        mentions = self._find_variable_mentions(answer, variables)
        logger.debug(f"Found {len(mentions)} potential variable mentions in answer")
        
        # Process each mention
        for var, matched_text, start_pos, end_pos in mentions:
            if var.id in assigned_variables:
                logger.debug(f"Skipping duplicate mention for variable: {var.name}")
                continue  # Skip if already assigned
            
            # Extract context around the mention
            context = self._extract_value_context(answer, end_pos, window=100)
            logger.debug(f"Extracted context for {var.name}: '{context[:60]}...'")
            
            # Try to match a value
            match_result = self.match_variable_value(context, var)
            
            if match_result:
                logger.info(f"Variable matched: {var.name}={match_result['value']} (confidence={match_result['confidence']:.2f})")
                assignment = self._generate_assignment(
                    variable=var,
                    value=match_result["value"],
                    confidence=match_result["confidence"],
                    source_text=context,
                )
                assignments.append(assignment)
                assigned_variables.add(var.id)
                
                # Generate SMT assertion
                smt_assertion = self.convert_assignment(assignment, var)
                smt_assertions.append(smt_assertion)
                logger.debug(f"Generated SMT assertion: {smt_assertion}")
            else:
                logger.debug(f"No value match found for variable {var.name} in context")
        
        # Try statement pattern matching for unassigned variables
        unassigned_vars = [v for v in variables if v.id not in assigned_variables]
        if unassigned_vars:
            logger.debug(f"Attempting pattern matching for {len(unassigned_vars)} unassigned variables")
        
        for var in unassigned_vars:
            # Try Chinese patterns
            for pattern in self.STATEMENT_PATTERNS_ZH:
                for match in pattern.finditer(answer):
                    subject = match.group(1).strip()
                    value_text = match.group(2).strip()
                    
                    # Check if subject relates to variable
                    if self._calculate_similarity(subject, var.name) > 0.5 or \
                       self._calculate_similarity(subject, var.description) > 0.5:
                        match_result = self.match_variable_value(value_text, var)
                        if match_result:
                            logger.info(f"Pattern matched (ZH): {var.name}={match_result['value']} from '{match.group(0)[:50]}...'")
                            assignment = self._generate_assignment(
                                variable=var,
                                value=match_result["value"],
                                confidence=match_result["confidence"] * 0.9,  # Slightly lower confidence
                                source_text=match.group(0),
                            )
                            assignments.append(assignment)
                            assigned_variables.add(var.id)
                            smt_assertions.append(self.convert_assignment(assignment, var))
                            break
                if var.id in assigned_variables:
                    break
            
            if var.id in assigned_variables:
                continue
            
            # Try English patterns
            for pattern in self.STATEMENT_PATTERNS_EN:
                for match in pattern.finditer(answer):
                    subject = match.group(1).strip()
                    value_text = match.group(2).strip()
                    
                    # Check if subject relates to variable
                    if self._calculate_similarity(subject, var.name) > 0.5 or \
                       self._calculate_similarity(subject, var.description) > 0.5:
                        match_result = self.match_variable_value(value_text, var)
                        if match_result:
                            logger.info(f"Pattern matched (EN): {var.name}={match_result['value']} from '{match.group(0)[:50]}...'")
                            assignment = self._generate_assignment(
                                variable=var,
                                value=match_result["value"],
                                confidence=match_result["confidence"] * 0.9,
                                source_text=match.group(0),
                            )
                            assignments.append(assignment)
                            assigned_variables.add(var.id)
                            smt_assertions.append(self.convert_assignment(assignment, var))
                            break
                if var.id in assigned_variables:
                    break
        
        # Identify unrecognized parts
        # Split answer into sentences and check which ones weren't matched
        sentences = re.split(r"[。.!?！？\n]+", answer)
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            # Check if this sentence contributed to any assignment
            matched = False
            for assignment in assignments:
                if sentence in assignment.source_text or assignment.source_text in sentence:
                    matched = True
                    break
            
            if not matched:
                unrecognized_parts.append(sentence)
        
        if unrecognized_parts:
            logger.debug(f"Unrecognized parts: {len(unrecognized_parts)} sentences")
        
        # Calculate overall confidence
        if assignments:
            overall_confidence = sum(a.confidence for a in assignments) / len(assignments)
        else:
            overall_confidence = 0.0
        
        # Log final summary
        logger.info(
            f"Answer analysis completed: "
            f"assignments={len(assignments)}/{len(variables)}, "
            f"smt_assertions={len(smt_assertions)}, "
            f"unrecognized_parts={len(unrecognized_parts)}, "
            f"overall_confidence={overall_confidence:.3f}"
        )
        
        # Log unassigned variables
        final_unassigned = [v.name for v in variables if v.id not in assigned_variables]
        if final_unassigned:
            logger.debug(f"Unassigned variables: {final_unassigned}")
        
        return AnalysisResult(
            assignments=assignments,
            smt_assertions=smt_assertions,
            unrecognized_parts=unrecognized_parts,
            overall_confidence=overall_confidence,
        )
