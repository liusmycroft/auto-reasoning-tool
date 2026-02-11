"""
SMT Converter for SMT Guardrails.

This module provides functionality to convert rules and variables
to SMT-LIB format for formal verification using SMT solvers like Z3.
"""

import re
from typing import Dict, List, Optional

from src.core.models import (
    ComparisonOperator,
    Conclusion,
    Condition,
    Rule,
    RuleType,
    SMTCode,
    Variable,
    VariableType,
)


class SMTConverter:
    """
    Converter for rules and variables to SMT-LIB format.
    
    Converts extracted rules and variable definitions into valid SMT-LIB
    code that can be processed by SMT solvers like Z3.
    """

    # Mapping from ComparisonOperator to SMT-LIB operators
    OPERATOR_MAP: Dict[ComparisonOperator, str] = {
        ComparisonOperator.EQ: "=",
        ComparisonOperator.NE: "distinct",
        ComparisonOperator.GT: ">",
        ComparisonOperator.LT: "<",
        ComparisonOperator.GE: ">=",
        ComparisonOperator.LE: "<=",
    }

    def __init__(self):
        """Initialize the SMTConverter."""
        self._enum_sort_names: Dict[str, str] = {}

    def _sanitize_name(self, name: str) -> str:
        """
        Sanitize a name for use in SMT-LIB.
        
        SMT-LIB identifiers must start with a letter or underscore
        and contain only letters, digits, and underscores.
        
        Args:
            name: The name to sanitize.
            
        Returns:
            Sanitized name safe for SMT-LIB.
        """
        # Replace invalid characters with underscores
        sanitized = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        
        # Ensure it starts with a letter or underscore
        if sanitized and sanitized[0].isdigit():
            sanitized = "_" + sanitized
        
        # Handle empty string
        if not sanitized:
            sanitized = "_var"
        
        return sanitized

    def _get_smt_sort(self, var_type: VariableType, variable: Optional[Variable] = None) -> str:
        """
        Get the SMT-LIB sort (type) for a variable type.
        
        Args:
            var_type: The variable type.
            variable: Optional variable for ENUM type to get sort name.
            
        Returns:
            SMT-LIB sort name.
        """
        if var_type == VariableType.BOOL:
            return "Bool"
        elif var_type == VariableType.INT:
            return "Int"
        elif var_type == VariableType.NUMBER:
            return "Real"
        elif var_type == VariableType.ENUM:
            if variable and variable.name in self._enum_sort_names:
                return self._enum_sort_names[variable.name]
            elif variable:
                sort_name = f"{self._sanitize_name(variable.name)}_Sort"
                self._enum_sort_names[variable.name] = sort_name
                return sort_name
            return "Int"  # Fallback for unknown enum
        return "Bool"  # Default fallback

    def _format_value(
        self,
        value,
        var_type: Optional[VariableType] = None,
        variable: Optional[Variable] = None,
    ) -> str:
        """
        Format a value for SMT-LIB.
        
        Args:
            value: The value to format.
            var_type: Optional variable type for context.
            variable: Optional variable for ENUM type.
            
        Returns:
            Formatted value string for SMT-LIB.
        """
        if isinstance(value, bool):
            return "true" if value else "false"
        elif isinstance(value, int):
            if value < 0:
                return f"(- {abs(value)})"
            return str(value)
        elif isinstance(value, float):
            # Handle special cases
            if value == 0.0:
                return "0.0"
            
            abs_value = abs(value)
            
            # Format as decimal for Real sort (avoid scientific notation)
            # SMT-LIB requires decimal notation, not scientific notation
            if abs_value == int(abs_value):
                formatted = f"{int(abs_value)}.0"
            elif abs_value < 1e-10 or abs_value > 1e10:
                # For very small or very large numbers, use a reasonable precision
                # to avoid scientific notation
                formatted = f"{abs_value:.15f}".rstrip('0')
                if formatted.endswith('.'):
                    formatted += '0'
            else:
                formatted = f"{abs_value:.15f}".rstrip('0')
                if formatted.endswith('.'):
                    formatted += '0'
            
            if value < 0:
                return f"(- {formatted})"
            return formatted
        elif isinstance(value, str):
            # For ENUM types, format as enum constant with prefix
            if var_type == VariableType.ENUM and variable:
                # Use prefixed constructor name to match the declaration
                return f"{self._sanitize_name(variable.name)}_{self._sanitize_name(value)}"
            # For string values that look like identifiers, use as-is
            if re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", value):
                return value
            # Otherwise, treat as a symbol
            return self._sanitize_name(value)
        return str(value)

    def _build_comparison(
        self,
        operator: ComparisonOperator,
        left: str,
        right: str,
    ) -> str:
        """
        Build an SMT-LIB comparison expression.
        
        Args:
            operator: The comparison operator.
            left: Left operand.
            right: Right operand.
            
        Returns:
            SMT-LIB comparison expression.
        """
        smt_op = self.OPERATOR_MAP.get(operator, "=")
        return f"({smt_op} {left} {right})"

    def generate_enum_declaration(self, variable: Variable) -> str:
        """
        Generate SMT-LIB declaration for an ENUM type variable.
        
        Creates a datatype declaration with all enum options as constructors.
        
        Args:
            variable: The ENUM variable to generate declaration for.
            
        Returns:
            SMT-LIB datatype declaration string.
        """
        if variable.type != VariableType.ENUM or not variable.enum_options:
            return ""
        
        sort_name = f"{self._sanitize_name(variable.name)}_Sort"
        self._enum_sort_names[variable.name] = sort_name
        
        # Build enum constructors with prefix to avoid naming conflicts
        constructors = []
        for option in variable.enum_options:
            # Prefix constructor names with the sort name to avoid conflicts
            constructor_name = f"{self._sanitize_name(variable.name)}_{self._sanitize_name(option.value)}"
            constructors.append(constructor_name)
        
        constructors_str = " ".join(constructors)
        return f"(declare-datatypes () (({sort_name} {constructors_str})))"

    def generate_variable_declaration(self, variable: Variable) -> str:
        """
        Generate SMT-LIB declaration for a variable.
        
        Args:
            variable: The variable to generate declaration for.
            
        Returns:
            SMT-LIB constant declaration string.
        """
        var_name = self._sanitize_name(variable.name)
        sort = self._get_smt_sort(variable.type, variable)
        return f"(declare-const {var_name} {sort})"

    def convert_variable(self, variable: Variable) -> str:
        """
        Convert a variable to SMT-LIB declarations.
        
        For ENUM types, this includes both the datatype declaration
        and the constant declaration.
        
        Args:
            variable: The variable to convert.
            
        Returns:
            SMT-LIB declaration string(s).
        """
        declarations = []
        
        # For ENUM types, first declare the datatype
        if variable.type == VariableType.ENUM and variable.enum_options:
            enum_decl = self.generate_enum_declaration(variable)
            if enum_decl:
                declarations.append(enum_decl)
        
        # Declare the variable constant
        var_decl = self.generate_variable_declaration(variable)
        declarations.append(var_decl)
        
        return "\n".join(declarations)

    def _convert_condition(
        self,
        condition: Condition,
        variables: List[Variable],
    ) -> str:
        """
        Convert a condition to SMT-LIB expression.
        
        Args:
            condition: The condition to convert.
            variables: List of available variables for context.
            
        Returns:
            SMT-LIB expression string.
        """
        # Find matching variable
        var = None
        var_name = self._sanitize_name(condition.subject)
        for v in variables:
            if self._sanitize_name(v.name) == var_name:
                var = v
                break
        
        # Format the value
        value = self._format_value(
            condition.object,
            var.type if var else None,
            var,
        )
        
        return self._build_comparison(condition.operator, var_name, value)

    def _convert_conclusion(
        self,
        conclusion: Conclusion,
        variables: List[Variable],
    ) -> str:
        """
        Convert a conclusion to SMT-LIB expression.
        
        Args:
            conclusion: The conclusion to convert.
            variables: List of available variables for context.
            
        Returns:
            SMT-LIB expression string.
        """
        # Find matching variable
        var = None
        var_name = self._sanitize_name(conclusion.subject)
        for v in variables:
            if self._sanitize_name(v.name) == var_name:
                var = v
                break
        
        # Format the value
        value = self._format_value(
            conclusion.object,
            var.type if var else None,
            var,
        )
        
        # Use operator if specified, otherwise default to equality
        operator = conclusion.operator if conclusion.operator else ComparisonOperator.EQ
        return self._build_comparison(operator, var_name, value)

    def convert_rule(self, rule: Rule, variables: List[Variable]) -> str:
        """
        Convert a rule to SMT-LIB assertion.
        
        Args:
            rule: The rule to convert.
            variables: List of available variables for context.
            
        Returns:
            SMT-LIB assertion string.
        """
        if rule.type == RuleType.CONDITIONAL and rule.condition:
            # Conditional rule: (assert (=> condition conclusion))
            condition_smt = self._convert_condition(rule.condition, variables)
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert (=> {condition_smt} {conclusion_smt}))"
        
        elif rule.type == RuleType.UNIVERSAL:
            # Universal rule: (assert (forall ...)) or simplified assertion
            # For simplicity, we treat universal rules as direct assertions
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert {conclusion_smt})"
        
        elif rule.type == RuleType.CONSTRAINT:
            # Constraint rule: direct assertion
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert {conclusion_smt})"
        
        else:
            # Default: assert the conclusion
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert {conclusion_smt})"

    def convert_all(self, rules: List[Rule], variables: List[Variable]) -> SMTCode:
        """
        Convert all rules and variables to complete SMT-LIB code.
        
        Args:
            rules: List of rules to convert.
            variables: List of variables to convert.
            
        Returns:
            SMTCode object containing declarations, assertions, and full code.
        """
        # Reset enum sort names for fresh conversion
        self._enum_sort_names = {}
        
        declarations: List[str] = []
        assertions: List[str] = []
        
        # First, generate enum datatype declarations
        for var in variables:
            if var.type == VariableType.ENUM and var.enum_options:
                enum_decl = self.generate_enum_declaration(var)
                if enum_decl:
                    declarations.append(enum_decl)
        
        # Then, generate variable declarations
        for var in variables:
            var_decl = self.generate_variable_declaration(var)
            declarations.append(var_decl)
        
        # Convert rules to assertions
        for rule in rules:
            assertion = self.convert_rule(rule, variables)
            assertions.append(assertion)
        
        # Build full SMT-LIB code
        full_code_parts = [
            "; SMT-LIB code generated by SMT Guardrails",
            "(set-logic ALL)",
            "",
            "; Declarations",
        ]
        full_code_parts.extend(declarations)
        full_code_parts.append("")
        full_code_parts.append("; Assertions (Rules)")
        full_code_parts.extend(assertions)
        full_code_parts.append("")
        full_code_parts.append("; Check satisfiability")
        full_code_parts.append("(check-sat)")
        full_code_parts.append("(get-model)")
        
        full_code = "\n".join(full_code_parts)
        
        return SMTCode(
            declarations=declarations,
            assertions=assertions,
            full_code=full_code,
        )

    def validate_syntax(self, code: str) -> bool:
        """
        Validate SMT-LIB syntax (basic validation).
        
        This performs basic syntactic checks. For full validation,
        the code should be passed to an actual SMT solver.
        
        Args:
            code: SMT-LIB code to validate.
            
        Returns:
            True if basic syntax is valid, False otherwise.
        """
        if not code or not code.strip():
            return False
        
        # Check for balanced parentheses
        paren_count = 0
        for char in code:
            if char == "(":
                paren_count += 1
            elif char == ")":
                paren_count -= 1
            if paren_count < 0:
                return False
        
        if paren_count != 0:
            return False
        
        # Check for required commands
        required_patterns = [
            r"\(declare-const\s+",
            r"\(assert\s+",
        ]
        
        # At least one declaration or assertion should be present
        has_content = False
        for pattern in required_patterns:
            if re.search(pattern, code):
                has_content = True
                break
        
        # Also check for datatype declarations (for enums)
        if re.search(r"\(declare-datatypes\s+", code):
            has_content = True
        
        return has_content
