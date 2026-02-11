"""
Property-based tests for SMTConverter.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the SMTConverter class.

**Validates: Requirements 3.1, 3.3**
"""

import uuid
from typing import List, Tuple

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.models import (
    ComparisonOperator,
    Conclusion,
    Condition,
    EnumOption,
    Rule,
    RuleType,
    SMTCode,
    SourceLocation,
    Variable,
    VariableType,
)
from src.core.smt_converter import SMTConverter
from src.core.z3_solver import Z3Solver


# =============================================================================
# Strategies for generating test data
# =============================================================================


def create_source_location() -> SourceLocation:
    """Create a default source location for testing."""
    return SourceLocation(
        document_id=str(uuid.uuid4()),
        section_index=0,
        line_number=1,
    )


# Strategy for generating valid variable names
@st.composite
def variable_name_strategy(draw) -> str:
    """
    Generate a valid variable name.
    
    Variable names must be valid identifiers that can be used in SMT-LIB.
    """
    # Start with a letter
    first_char = draw(st.sampled_from("abcdefghijklmnopqrstuvwxyz"))
    # Rest can be letters, digits, or underscores
    rest_length = draw(st.integers(min_value=0, max_value=15))
    rest_chars = draw(st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789_",
        min_size=rest_length,
        max_size=rest_length,
    ))
    return first_char + rest_chars


# Strategy for generating BOOL variables
@st.composite
def bool_variable_strategy(draw) -> Variable:
    """Generate a BOOL type variable."""
    name = draw(variable_name_strategy())
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.BOOL,
        description=f"Boolean variable {name}",
        source_text=f"{name}: boolean variable",
        source_location=create_source_location(),
    )


# Strategy for generating INT variables
@st.composite
def int_variable_strategy(draw) -> Variable:
    """Generate an INT type variable."""
    name = draw(variable_name_strategy())
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.INT,
        description=f"Integer variable {name}",
        source_text=f"{name}: integer variable",
        source_location=create_source_location(),
    )


# Strategy for generating NUMBER variables
@st.composite
def number_variable_strategy(draw) -> Variable:
    """Generate a NUMBER type variable."""
    name = draw(variable_name_strategy())
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.NUMBER,
        description=f"Number variable {name}",
        source_text=f"{name}: number variable",
        source_location=create_source_location(),
    )


# Strategy for generating enum option values
@st.composite
def enum_option_value_strategy(draw) -> str:
    """Generate a valid enum option value."""
    # Start with a letter
    first_char = draw(st.sampled_from("abcdefghijklmnopqrstuvwxyz"))
    # Rest can be letters, digits, or underscores
    rest_length = draw(st.integers(min_value=0, max_value=10))
    rest_chars = draw(st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789_",
        min_size=rest_length,
        max_size=rest_length,
    ))
    return first_char + rest_chars


# Strategy for generating ENUM variables
@st.composite
def enum_variable_strategy(draw) -> Variable:
    """Generate an ENUM type variable with options."""
    name = draw(variable_name_strategy())
    
    # Generate 2-5 unique enum options
    num_options = draw(st.integers(min_value=2, max_value=5))
    option_values = draw(st.lists(
        enum_option_value_strategy(),
        min_size=num_options,
        max_size=num_options,
        unique=True,
    ))
    
    enum_options = [
        EnumOption(value=val, description=f"Option {val}")
        for val in option_values
    ]
    
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.ENUM,
        description=f"Enum variable {name}",
        enum_options=enum_options,
        source_text=f"{name}: enum variable with options {option_values}",
        source_location=create_source_location(),
    )


# Strategy for generating any type of variable
@st.composite
def variable_strategy(draw) -> Variable:
    """Generate a variable of any type."""
    var_type = draw(st.sampled_from(list(VariableType)))
    
    if var_type == VariableType.BOOL:
        return draw(bool_variable_strategy())
    elif var_type == VariableType.INT:
        return draw(int_variable_strategy())
    elif var_type == VariableType.NUMBER:
        return draw(number_variable_strategy())
    else:  # ENUM
        return draw(enum_variable_strategy())


# Strategy for generating a list of unique variables
@st.composite
def variable_list_strategy(draw, min_vars: int = 1, max_vars: int = 5) -> List[Variable]:
    """Generate a list of unique variables."""
    num_vars = draw(st.integers(min_value=min_vars, max_value=max_vars))
    variables = []
    used_names = set()
    
    for _ in range(num_vars):
        var = draw(variable_strategy())
        
        # Ensure unique names
        original_name = var.name
        counter = 1
        while var.name in used_names:
            var = Variable(
                id=var.id,
                name=f"{original_name}_{counter}",
                type=var.type,
                description=var.description,
                enum_options=var.enum_options,
                source_text=var.source_text,
                source_location=var.source_location,
            )
            counter += 1
        
        used_names.add(var.name)
        variables.append(var)
    
    return variables


# Strategy for generating comparison operators
comparison_operator_strategy = st.sampled_from(list(ComparisonOperator))


# Strategy for generating a value appropriate for a variable type
@st.composite
def value_for_type_strategy(draw, var_type: VariableType, variable: Variable = None):
    """Generate a value appropriate for the given variable type."""
    if var_type == VariableType.BOOL:
        return draw(st.booleans())
    elif var_type == VariableType.INT:
        return draw(st.integers(min_value=-1000, max_value=1000))
    elif var_type == VariableType.NUMBER:
        return draw(st.floats(min_value=-1000.0, max_value=1000.0, allow_nan=False, allow_infinity=False))
    else:  # ENUM
        if variable and variable.enum_options:
            return draw(st.sampled_from([opt.value for opt in variable.enum_options]))
        return "default_option"


# Strategy for generating a condition based on a variable
@st.composite
def condition_for_variable_strategy(draw, variable: Variable) -> Condition:
    """Generate a condition that references the given variable."""
    # For BOOL and ENUM, use equality; for INT and NUMBER, use any operator
    if variable.type in (VariableType.BOOL, VariableType.ENUM):
        operator = ComparisonOperator.EQ
    else:
        operator = draw(comparison_operator_strategy)
    
    value = draw(value_for_type_strategy(variable.type, variable))
    
    return Condition(
        subject=variable.name,
        predicate="is",
        object=value,
        operator=operator,
    )


# Strategy for generating a conclusion based on a variable
@st.composite
def conclusion_for_variable_strategy(draw, variable: Variable) -> Conclusion:
    """Generate a conclusion that references the given variable."""
    # For BOOL and ENUM, use equality; for INT and NUMBER, use any operator
    if variable.type in (VariableType.BOOL, VariableType.ENUM):
        operator = ComparisonOperator.EQ
    else:
        operator = draw(comparison_operator_strategy)
    
    value = draw(value_for_type_strategy(variable.type, variable))
    
    return Conclusion(
        subject=variable.name,
        predicate="should be",
        object=value,
        operator=operator,
    )


# Strategy for generating a conditional rule
@st.composite
def conditional_rule_strategy(draw, variables: List[Variable]) -> Rule:
    """Generate a conditional rule using the given variables."""
    assume(len(variables) >= 1)
    
    # Pick variables for condition and conclusion
    condition_var = draw(st.sampled_from(variables))
    conclusion_var = draw(st.sampled_from(variables))
    
    condition = draw(condition_for_variable_strategy(condition_var))
    conclusion = draw(conclusion_for_variable_strategy(conclusion_var))
    
    return Rule(
        id=str(uuid.uuid4()),
        type=RuleType.CONDITIONAL,
        condition=condition,
        conclusion=conclusion,
        source_text=f"If {condition_var.name} then {conclusion_var.name}",
        source_location=create_source_location(),
        referenced_variables=[condition_var.name, conclusion_var.name],
    )


# Strategy for generating a universal rule
@st.composite
def universal_rule_strategy(draw, variables: List[Variable]) -> Rule:
    """Generate a universal rule using the given variables."""
    assume(len(variables) >= 1)
    
    conclusion_var = draw(st.sampled_from(variables))
    conclusion = draw(conclusion_for_variable_strategy(conclusion_var))
    
    return Rule(
        id=str(uuid.uuid4()),
        type=RuleType.UNIVERSAL,
        condition=None,
        conclusion=conclusion,
        source_text=f"All must have {conclusion_var.name}",
        source_location=create_source_location(),
        referenced_variables=[conclusion_var.name],
    )


# Strategy for generating a constraint rule
@st.composite
def constraint_rule_strategy(draw, variables: List[Variable]) -> Rule:
    """Generate a constraint rule using the given variables."""
    assume(len(variables) >= 1)
    
    conclusion_var = draw(st.sampled_from(variables))
    conclusion = draw(conclusion_for_variable_strategy(conclusion_var))
    
    return Rule(
        id=str(uuid.uuid4()),
        type=RuleType.CONSTRAINT,
        condition=None,
        conclusion=conclusion,
        source_text=f"Constraint on {conclusion_var.name}",
        source_location=create_source_location(),
        referenced_variables=[conclusion_var.name],
    )


# Strategy for generating any type of rule
@st.composite
def rule_strategy(draw, variables: List[Variable]) -> Rule:
    """Generate a rule of any type using the given variables."""
    rule_type = draw(st.sampled_from([RuleType.CONDITIONAL, RuleType.UNIVERSAL, RuleType.CONSTRAINT]))
    
    if rule_type == RuleType.CONDITIONAL:
        return draw(conditional_rule_strategy(variables))
    elif rule_type == RuleType.UNIVERSAL:
        return draw(universal_rule_strategy(variables))
    else:
        return draw(constraint_rule_strategy(variables))


# Strategy for generating a list of rules
@st.composite
def rule_list_strategy(draw, variables: List[Variable], min_rules: int = 1, max_rules: int = 5) -> List[Rule]:
    """Generate a list of rules using the given variables."""
    assume(len(variables) >= 1)
    
    num_rules = draw(st.integers(min_value=min_rules, max_value=max_rules))
    rules = []
    
    for _ in range(num_rules):
        rule = draw(rule_strategy(variables))
        rules.append(rule)
    
    return rules


# Strategy for generating a complete test case with variables and rules
@st.composite
def variables_and_rules_strategy(draw) -> Tuple[List[Variable], List[Rule]]:
    """Generate a complete set of variables and rules."""
    variables = draw(variable_list_strategy(min_vars=1, max_vars=5))
    rules = draw(rule_list_strategy(variables, min_rules=1, max_rules=5))
    return (variables, rules)


# =============================================================================
# Property Tests - Property 7: SMT-LIB语法正确性
# =============================================================================


class TestProperty7SMTLibSyntaxCorrectness:
    """
    Property 7: SMT-LIB语法正确性
    
    对于任意有效的规则和变量集合，SMT转换器生成的SMT-LIB代码
    应能被Z3求解器成功解析而不产生语法错误。
    
    **Validates: Requirements 3.1, 3.3**
    """

    @given(data=variables_and_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_generated_smt_code_is_parseable_by_z3(
        self, data: Tuple[List[Variable], List[Rule]]
    ):
        """
        For any valid set of rules and variables, the generated SMT-LIB code
        should be successfully parsed by Z3 solver without syntax errors.
        
        Feature: smt-guardrails, Property 7: 生成的SMT-LIB代码可被Z3解析
        **Validates: Requirements 3.1, 3.3**
        """
        variables, rules = data
        
        converter = SMTConverter()
        smt_code = converter.convert_all(rules, variables)
        
        # Verify the code is not empty
        assert smt_code.full_code, (
            f"Generated SMT-LIB code should not be empty.\n"
            f"Variables: {[v.name for v in variables]}\n"
            f"Rules: {[r.source_text for r in rules]}"
        )
        
        # Use Z3Solver to validate syntax
        z3_solver = Z3Solver()
        is_valid = z3_solver.validate_syntax(smt_code.full_code)
        
        assert is_valid, (
            f"Generated SMT-LIB code should be valid Z3 syntax.\n"
            f"Variables: {[v.name for v in variables]}\n"
            f"Rules: {[r.source_text for r in rules]}\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(variables=variable_list_strategy(min_vars=1, max_vars=5))
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_variable_declarations_are_valid_smt_lib(
        self, variables: List[Variable]
    ):
        """
        For any valid set of variables, the generated variable declarations
        should be valid SMT-LIB syntax.
        
        Feature: smt-guardrails, Property 7: 变量声明是有效的SMT-LIB语法
        **Validates: Requirement 3.3**
        """
        converter = SMTConverter()
        
        # Generate SMT code with just variables (no rules)
        smt_code = converter.convert_all([], variables)
        
        # Verify declarations are generated
        assert len(smt_code.declarations) > 0, (
            f"Should generate declarations for variables.\n"
            f"Variables: {[v.name for v in variables]}"
        )
        
        # Use Z3Solver to validate syntax
        z3_solver = Z3Solver()
        is_valid = z3_solver.validate_syntax(smt_code.full_code)
        
        assert is_valid, (
            f"Variable declarations should be valid Z3 syntax.\n"
            f"Variables: {[v.name for v in variables]}\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(data=variables_and_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_rule_assertions_are_valid_smt_lib(
        self, data: Tuple[List[Variable], List[Rule]]
    ):
        """
        For any valid set of rules, the generated assertions should be
        valid SMT-LIB syntax.
        
        Feature: smt-guardrails, Property 7: 规则断言是有效的SMT-LIB语法
        **Validates: Requirement 3.1**
        """
        variables, rules = data
        
        converter = SMTConverter()
        smt_code = converter.convert_all(rules, variables)
        
        # Verify assertions are generated for rules
        assert len(smt_code.assertions) == len(rules), (
            f"Should generate one assertion per rule.\n"
            f"Expected: {len(rules)} assertions\n"
            f"Got: {len(smt_code.assertions)} assertions"
        )
        
        # Use Z3Solver to validate syntax
        z3_solver = Z3Solver()
        is_valid = z3_solver.validate_syntax(smt_code.full_code)
        
        assert is_valid, (
            f"Rule assertions should be valid Z3 syntax.\n"
            f"Rules: {[r.source_text for r in rules]}\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(variable=enum_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_enum_declarations_are_valid_smt_lib(
        self, variable: Variable
    ):
        """
        For any ENUM variable, the generated datatype declaration should be
        valid SMT-LIB syntax.
        
        Feature: smt-guardrails, Property 7: 枚举声明是有效的SMT-LIB语法
        **Validates: Requirement 3.3**
        """
        converter = SMTConverter()
        
        # Generate SMT code with just the enum variable
        smt_code = converter.convert_all([], [variable])
        
        # Verify enum declaration is generated
        has_datatype_decl = any(
            "declare-datatypes" in decl for decl in smt_code.declarations
        )
        assert has_datatype_decl, (
            f"Should generate datatype declaration for ENUM variable.\n"
            f"Variable: {variable.name}\n"
            f"Options: {[opt.value for opt in variable.enum_options]}\n"
            f"Declarations: {smt_code.declarations}"
        )
        
        # Use Z3Solver to validate syntax
        z3_solver = Z3Solver()
        is_valid = z3_solver.validate_syntax(smt_code.full_code)
        
        assert is_valid, (
            f"ENUM declaration should be valid Z3 syntax.\n"
            f"Variable: {variable.name}\n"
            f"Options: {[opt.value for opt in variable.enum_options]}\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(data=variables_and_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_generated_code_has_balanced_parentheses(
        self, data: Tuple[List[Variable], List[Rule]]
    ):
        """
        For any generated SMT-LIB code, parentheses should be balanced.
        
        Feature: smt-guardrails, Property 7: 生成的代码括号平衡
        **Validates: Requirement 3.3**
        """
        variables, rules = data
        
        converter = SMTConverter()
        smt_code = converter.convert_all(rules, variables)
        
        # Count parentheses
        open_count = smt_code.full_code.count("(")
        close_count = smt_code.full_code.count(")")
        
        assert open_count == close_count, (
            f"Parentheses should be balanced.\n"
            f"Open: {open_count}, Close: {close_count}\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(data=variables_and_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_converter_validate_syntax_agrees_with_z3(
        self, data: Tuple[List[Variable], List[Rule]]
    ):
        """
        The converter's validate_syntax method should agree with Z3's parsing.
        
        Feature: smt-guardrails, Property 7: 转换器语法验证与Z3一致
        **Validates: Requirement 3.3**
        """
        variables, rules = data
        
        converter = SMTConverter()
        smt_code = converter.convert_all(rules, variables)
        
        # Both validation methods should agree
        converter_valid = converter.validate_syntax(smt_code.full_code)
        
        z3_solver = Z3Solver()
        z3_valid = z3_solver.validate_syntax(smt_code.full_code)
        
        # If Z3 says it's valid, converter should too
        if z3_valid:
            assert converter_valid, (
                f"Converter should validate code that Z3 accepts.\n"
                f"Generated code:\n{smt_code.full_code}"
            )

    @given(rule=conditional_rule_strategy(
        [Variable(
            id=str(uuid.uuid4()),
            name="test_var",
            type=VariableType.INT,
            description="Test variable",
            source_text="test_var: integer",
            source_location=SourceLocation(document_id="test", section_index=0, line_number=1),
        )]
    ))
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_conditional_rule_generates_implication(
        self, rule: Rule
    ):
        """
        For any conditional rule, the generated SMT-LIB should contain
        an implication (=>).
        
        Feature: smt-guardrails, Property 7: 条件规则生成蕴含式
        **Validates: Requirement 3.1**
        """
        variables = [Variable(
            id=str(uuid.uuid4()),
            name="test_var",
            type=VariableType.INT,
            description="Test variable",
            source_text="test_var: integer",
            source_location=SourceLocation(document_id="test", section_index=0, line_number=1),
        )]
        
        converter = SMTConverter()
        assertion = converter.convert_rule(rule, variables)
        
        # Conditional rules should generate implications
        assert "=>" in assertion, (
            f"Conditional rule should generate implication.\n"
            f"Rule: {rule.source_text}\n"
            f"Generated assertion: {assertion}"
        )
        
        # Should be wrapped in assert
        assert assertion.startswith("(assert"), (
            f"Rule should be wrapped in assert.\n"
            f"Generated assertion: {assertion}"
        )

    @given(data=variables_and_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_generated_code_contains_check_sat(
        self, data: Tuple[List[Variable], List[Rule]]
    ):
        """
        For any generated SMT-LIB code, it should contain (check-sat) command.
        
        Feature: smt-guardrails, Property 7: 生成的代码包含check-sat命令
        **Validates: Requirement 3.3**
        """
        variables, rules = data
        
        converter = SMTConverter()
        smt_code = converter.convert_all(rules, variables)
        
        assert "(check-sat)" in smt_code.full_code, (
            f"Generated code should contain (check-sat) command.\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(data=variables_and_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_generated_code_sets_logic(
        self, data: Tuple[List[Variable], List[Rule]]
    ):
        """
        For any generated SMT-LIB code, it should set the logic.
        
        Feature: smt-guardrails, Property 7: 生成的代码设置逻辑
        **Validates: Requirement 3.3**
        """
        variables, rules = data
        
        converter = SMTConverter()
        smt_code = converter.convert_all(rules, variables)
        
        assert "(set-logic" in smt_code.full_code, (
            f"Generated code should set the logic.\n"
            f"Generated code:\n{smt_code.full_code}"
        )

    @given(variable=bool_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_bool_variable_uses_bool_sort(
        self, variable: Variable
    ):
        """
        For any BOOL variable, the declaration should use Bool sort.
        
        Feature: smt-guardrails, Property 7: 布尔变量使用Bool排序
        **Validates: Requirement 3.3**
        """
        converter = SMTConverter()
        declaration = converter.generate_variable_declaration(variable)
        
        assert "Bool" in declaration, (
            f"BOOL variable should use Bool sort.\n"
            f"Variable: {variable.name}\n"
            f"Declaration: {declaration}"
        )

    @given(variable=int_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_int_variable_uses_int_sort(
        self, variable: Variable
    ):
        """
        For any INT variable, the declaration should use Int sort.
        
        Feature: smt-guardrails, Property 7: 整数变量使用Int排序
        **Validates: Requirement 3.3**
        """
        converter = SMTConverter()
        declaration = converter.generate_variable_declaration(variable)
        
        assert "Int" in declaration, (
            f"INT variable should use Int sort.\n"
            f"Variable: {variable.name}\n"
            f"Declaration: {declaration}"
        )

    @given(variable=number_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_number_variable_uses_real_sort(
        self, variable: Variable
    ):
        """
        For any NUMBER variable, the declaration should use Real sort.
        
        Feature: smt-guardrails, Property 7: 数值变量使用Real排序
        **Validates: Requirement 3.3**
        """
        converter = SMTConverter()
        declaration = converter.generate_variable_declaration(variable)
        
        assert "Real" in declaration, (
            f"NUMBER variable should use Real sort.\n"
            f"Variable: {variable.name}\n"
            f"Declaration: {declaration}"
        )

