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
        self._variable_map: Dict[str, Variable] = {}

    def _sanitize_name(self, name: str) -> str:
        """Sanitize a name for use in SMT-LIB."""
        sanitized = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        if sanitized and sanitized[0].isdigit():
            sanitized = "_" + sanitized
        if not sanitized:
            sanitized = "_var"
        return sanitized

    def _get_smt_sort(self, var_type: VariableType, variable: Optional[Variable] = None) -> str:
        """Get the SMT-LIB sort (type) for a variable type."""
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
            return "Int"
        return "Bool"

    def _format_value(
        self,
        value,
        var_type: Optional[VariableType] = None,
        variable: Optional[Variable] = None,
    ) -> str:
        """Format a value for SMT-LIB."""
        if isinstance(value, bool):
            return "true" if value else "false"
        elif isinstance(value, int):
            if value < 0:
                return f"(- {abs(value)})"
            return str(value)
        elif isinstance(value, float):
            if value == 0.0:
                return "0.0"
            abs_value = abs(value)
            if abs_value == int(abs_value):
                formatted = f"{int(abs_value)}.0"
            else:
                formatted = f"{abs_value:.15f}".rstrip('0')
                if formatted.endswith('.'):
                    formatted += '0'
            if value < 0:
                return f"(- {formatted})"
            return formatted
        elif isinstance(value, str):
            if var_type == VariableType.ENUM and variable:
                return f"{self._sanitize_name(variable.name)}_{self._sanitize_name(value)}"
            if re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", value):
                return value
            return self._sanitize_name(value)
        return str(value)

    def _build_comparison(
        self,
        operator: ComparisonOperator,
        left: str,
        right: str,
    ) -> str:
        """Build an SMT-LIB comparison expression."""
        smt_op = self.OPERATOR_MAP.get(operator, "=")
        # Clean up the right value - remove .0 for integers
        if isinstance(right, str) and right.endswith('.0'):
            right = right[:-2]
        return f"({smt_op} {left} {right})"

    def generate_enum_declaration(self, variable: Variable) -> str:
        """Generate SMT-LIB declaration for an ENUM type variable."""
        if variable.type != VariableType.ENUM or not variable.enum_options:
            return ""
        
        sort_name = f"{self._sanitize_name(variable.name)}_Sort"
        self._enum_sort_names[variable.name] = sort_name
        
        constructors = []
        for option in variable.enum_options:
            constructor_name = f"{self._sanitize_name(variable.name)}_{self._sanitize_name(option.value)}"
            constructors.append(constructor_name)
        
        constructors_str = " ".join(constructors)
        return f"(declare-datatypes () (({sort_name} {constructors_str})))"

    def generate_variable_declaration(self, variable: Variable) -> str:
        """Generate SMT-LIB declaration for a variable."""
        var_name = self._sanitize_name(variable.name)
        sort = self._get_smt_sort(variable.type, variable)
        return f"(declare-const {var_name} {sort})"

    def convert_variable(self, variable: Variable) -> str:
        """Convert a variable to SMT-LIB declarations."""
        declarations = []
        
        if variable.type == VariableType.ENUM and variable.enum_options:
            enum_decl = self.generate_enum_declaration(variable)
            if enum_decl:
                declarations.append(enum_decl)
        
        var_decl = self.generate_variable_declaration(variable)
        declarations.append(var_decl)
        
        return "\n".join(declarations)

    def _convert_condition(
        self,
        condition: Condition,
        variables: List[Variable],
    ) -> str:
        """Convert a condition to SMT-LIB expression."""
        var = None
        var_name = self._sanitize_name(condition.subject)
        for v in variables:
            if self._sanitize_name(v.name) == var_name:
                var = v
                break
        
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
        """Convert a conclusion to SMT-LIB expression."""
        var = None
        var_name = self._sanitize_name(conclusion.subject)
        for v in variables:
            if self._sanitize_name(v.name) == var_name:
                var = v
                break
        
        value = self._format_value(
            conclusion.object,
            var.type if var else None,
            var,
        )
        
        operator = conclusion.operator if conclusion.operator else ComparisonOperator.EQ
        return self._build_comparison(operator, var_name, value)

    def convert_rule(self, rule: Rule, variables: List[Variable]) -> str:
        """
        Convert a rule to SMT-LIB assertion.
        
        For conditional rules like "只有正式员工才能享受5天以上的休假":
        - Condition: is_formal_employee = true
        - Conclusion: vacation_days >= 5
        - SMT: (assert (=> (= is_formal_employee true) (>= vacation_days 5)))
        
        This means: IF is_formal_employee THEN vacation_days >= 5
        """
        if rule.type == RuleType.CONDITIONAL and rule.condition:
            condition_smt = self._convert_condition(rule.condition, variables)
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert (=> {condition_smt} {conclusion_smt}))"
        
        elif rule.type == RuleType.UNIVERSAL:
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert {conclusion_smt})"
        
        elif rule.type == RuleType.CONSTRAINT:
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert {conclusion_smt})"
        
        else:
            conclusion_smt = self._convert_conclusion(rule.conclusion, variables)
            return f"(assert {conclusion_smt})"

    def convert_all(self, rules: List[Rule], variables: List[Variable]) -> SMTCode:
        """
        Convert all rules and variables to complete SMT-LIB code.
        
        Example output for "只有正式员工才能享受5天以上的休假":
        
        ; SMT-LIB code generated by SMT Guardrails
        (set-logic ALL)
        
        ; Declarations
        (declare-const is_formal_employee Bool)
        (declare-const vacation_days Int)
        
        ; Assertions (Rules)
        (assert (=> (= is_formal_employee true) (>= vacation_days 5)))
        
        ; Check satisfiability
        (check-sat)
        (get-model)
        """
        self._enum_sort_names = {}
        self._variable_map = {v.name: v for v in variables}
        
        declarations: List[str] = []
        assertions: List[str] = []
        
        # Generate enum datatype declarations first
        for var in variables:
            if var.type == VariableType.ENUM and var.enum_options:
                enum_decl = self.generate_enum_declaration(var)
                if enum_decl:
                    declarations.append(enum_decl)
        
        # Generate variable declarations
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
        """Validate SMT-LIB syntax (basic validation)."""
        if not code or not code.strip():
            return False
        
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
        
        required_patterns = [
            r"\(declare-const\s+",
            r"\(assert\s+",
        ]
        
        has_content = False
        for pattern in required_patterns:
            if re.search(pattern, code):
                has_content = True
                break
        
        if re.search(r"\(declare-datatypes\s+", code):
            has_content = True
        
        return has_content
