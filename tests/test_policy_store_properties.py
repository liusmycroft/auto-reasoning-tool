"""
Property-based tests for PolicyStore.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the PolicyStore class.

**Validates: Requirements 3.6, 7.1, 7.2, 7.3, 7.4, 7.5**

Properties tested:
- Property 9: 知识库存储round-trip
- Property 16: 知识库CRUD一致性
- Property 17: 按文档来源查询正确性
"""

import asyncio
import shutil
import tempfile
import uuid
from enum import Enum
from typing import List, Tuple

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume
from hypothesis.stateful import RuleBasedStateMachine, rule, initialize, Bundle

from src.core.models import (
    ComparisonOperator,
    Conclusion,
    Condition,
    EnumOption,
    Rule,
    RuleType,
    SourceLocation,
    Variable,
    VariableType,
)
from src.storage.policy_store import PolicyStore


# =============================================================================
# Strategies for generating test data
# =============================================================================


def create_source_location(document_id: str = None) -> SourceLocation:
    """Create a source location for testing."""
    return SourceLocation(
        document_id=document_id or str(uuid.uuid4()),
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
    first_char = draw(st.sampled_from("abcdefghijklmnopqrstuvwxyz"))
    rest_length = draw(st.integers(min_value=0, max_value=10))
    rest_chars = draw(st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789_",
        min_size=rest_length,
        max_size=rest_length,
    ))
    return first_char + rest_chars


# Strategy for generating enum option values
@st.composite
def enum_option_value_strategy(draw) -> str:
    """Generate a valid enum option value."""
    first_char = draw(st.sampled_from("abcdefghijklmnopqrstuvwxyz"))
    rest_length = draw(st.integers(min_value=0, max_value=8))
    rest_chars = draw(st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789_",
        min_size=rest_length,
        max_size=rest_length,
    ))
    return first_char + rest_chars


# Strategy for generating BOOL variables
@st.composite
def bool_variable_strategy(draw, document_id: str = None) -> Variable:
    """Generate a BOOL type variable."""
    name = draw(variable_name_strategy())
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.BOOL,
        description=f"Boolean variable {name}",
        source_text=f"{name}: boolean variable",
        source_location=create_source_location(document_id),
    )


# Strategy for generating INT variables
@st.composite
def int_variable_strategy(draw, document_id: str = None) -> Variable:
    """Generate an INT type variable."""
    name = draw(variable_name_strategy())
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.INT,
        description=f"Integer variable {name}",
        source_text=f"{name}: integer variable",
        source_location=create_source_location(document_id),
    )


# Strategy for generating NUMBER variables
@st.composite
def number_variable_strategy(draw, document_id: str = None) -> Variable:
    """Generate a NUMBER type variable."""
    name = draw(variable_name_strategy())
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.NUMBER,
        description=f"Number variable {name}",
        source_text=f"{name}: number variable",
        source_location=create_source_location(document_id),
    )


# Strategy for generating ENUM variables
@st.composite
def enum_variable_strategy(draw, document_id: str = None) -> Variable:
    """Generate an ENUM type variable with options."""
    name = draw(variable_name_strategy())
    
    num_options = draw(st.integers(min_value=2, max_value=4))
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
        source_location=create_source_location(document_id),
    )


# Strategy for generating any type of variable
@st.composite
def variable_strategy(draw, document_id: str = None) -> Variable:
    """Generate a variable of any type."""
    var_type = draw(st.sampled_from(list(VariableType)))
    
    if var_type == VariableType.BOOL:
        return draw(bool_variable_strategy(document_id))
    elif var_type == VariableType.INT:
        return draw(int_variable_strategy(document_id))
    elif var_type == VariableType.NUMBER:
        return draw(number_variable_strategy(document_id))
    else:  # ENUM
        return draw(enum_variable_strategy(document_id))


# Strategy for generating a list of unique variables
@st.composite
def variable_list_strategy(draw, min_vars: int = 1, max_vars: int = 3, document_id: str = None) -> List[Variable]:
    """Generate a list of unique variables."""
    num_vars = draw(st.integers(min_value=min_vars, max_value=max_vars))
    variables = []
    used_names = set()
    
    for _ in range(num_vars):
        var = draw(variable_strategy(document_id))
        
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
        return draw(st.integers(min_value=-100, max_value=100))
    elif var_type == VariableType.NUMBER:
        return draw(st.floats(min_value=-100.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    else:  # ENUM
        if variable and variable.enum_options:
            return draw(st.sampled_from([opt.value for opt in variable.enum_options]))
        return "default_option"


# Strategy for generating a condition based on a variable
@st.composite
def condition_for_variable_strategy(draw, variable: Variable) -> Condition:
    """Generate a condition that references the given variable."""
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
def conditional_rule_strategy(draw, variables: List[Variable], document_id: str = None) -> Rule:
    """Generate a conditional rule using the given variables."""
    assume(len(variables) >= 1)
    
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
        source_location=create_source_location(document_id),
        referenced_variables=[condition_var.name, conclusion_var.name],
    )


# Strategy for generating a universal rule
@st.composite
def universal_rule_strategy(draw, variables: List[Variable], document_id: str = None) -> Rule:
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
        source_location=create_source_location(document_id),
        referenced_variables=[conclusion_var.name],
    )


# Strategy for generating any type of rule
@st.composite
def rule_strategy(draw, variables: List[Variable], document_id: str = None) -> Rule:
    """Generate a rule of any type using the given variables."""
    rule_type = draw(st.sampled_from([RuleType.CONDITIONAL, RuleType.UNIVERSAL, RuleType.CONSTRAINT]))
    
    if rule_type == RuleType.CONDITIONAL:
        return draw(conditional_rule_strategy(variables, document_id))
    else:
        return draw(universal_rule_strategy(variables, document_id))


# Strategy for generating a list of rules
@st.composite
def rule_list_strategy(draw, variables: List[Variable], min_rules: int = 1, max_rules: int = 3, document_id: str = None) -> List[Rule]:
    """Generate a list of rules using the given variables."""
    assume(len(variables) >= 1)
    
    num_rules = draw(st.integers(min_value=min_rules, max_value=max_rules))
    rules = []
    
    for _ in range(num_rules):
        rule = draw(rule_strategy(variables, document_id))
        rules.append(rule)
    
    return rules


# Strategy for generating SMT code
@st.composite
def smt_code_strategy(draw) -> str:
    """Generate a simple SMT-LIB code string."""
    var_name = draw(variable_name_strategy())
    value = draw(st.integers(min_value=-100, max_value=100))
    return f"(assert (= {var_name} {value}))"


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def temp_data_dir():
    """Create a temporary directory for test data."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def policy_store(temp_data_dir):
    """Create a PolicyStore instance with temporary directory."""
    return PolicyStore(data_dir=temp_data_dir)


def run_async(coro):
    """Helper to run async coroutines in sync context."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


# =============================================================================
# Property 9: 知识库存储round-trip
# =============================================================================


class TestProperty9KnowledgeBaseRoundTrip:
    """
    Property 9: 知识库存储round-trip
    
    对于任意规则或变量，存储到知识库后再查询，应能获取到语义等价的规则或变量。
    
    **Validates: Requirements 3.6, 7.1**
    """

    @given(variable=variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_variable_round_trip(self, variable: Variable):
        """
        For any variable, after storing to the knowledge base and querying,
        you should be able to retrieve a semantically equivalent variable.
        
        Feature: smt-guardrails, Property 9: 变量存储round-trip
        **Validates: Requirements 3.6, 7.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            # Create policy and document
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Store variable
            smt_code = f"(declare-const {variable.name} Int)"
            run_async(store.store_variable(
                policy_id=policy.id,
                document_id=document.id,
                variable=variable,
                smt_code=smt_code,
            ))
            
            # Retrieve variable
            retrieved_vars = run_async(store.get_variables_by_policy(policy.id))
            
            # Verify round-trip
            assert len(retrieved_vars) == 1, "Should retrieve exactly one variable"
            retrieved = retrieved_vars[0]
            
            # Check semantic equivalence
            assert retrieved.id == variable.id, "Variable ID should match"
            assert retrieved.variable.name == variable.name, "Variable name should match"
            assert retrieved.variable.type == variable.type, "Variable type should match"
            assert retrieved.variable.description == variable.description, "Variable description should match"
            assert retrieved.smt_code == smt_code, "SMT code should match"
            
            # For ENUM types, check options
            if variable.type == VariableType.ENUM:
                assert retrieved.variable.enum_options is not None
                original_values = {opt.value for opt in variable.enum_options}
                retrieved_values = {opt.value for opt in retrieved.variable.enum_options}
                assert original_values == retrieved_values, "Enum options should match"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_rule_round_trip(self, data):
        """
        For any rule, after storing to the knowledge base and querying,
        you should be able to retrieve a semantically equivalent rule.
        
        Feature: smt-guardrails, Property 9: 规则存储round-trip
        **Validates: Requirements 3.6, 7.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            # Create policy and document
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Generate variables and rule
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=3))
            rule = data.draw(rule_strategy(variables))
            
            # Store rule
            smt_code = data.draw(smt_code_strategy())
            run_async(store.store_rule(
                policy_id=policy.id,
                document_id=document.id,
                rule=rule,
                smt_code=smt_code,
            ))
            
            # Retrieve rule
            retrieved_rules = run_async(store.get_rules_by_policy(policy.id))
            
            # Verify round-trip
            assert len(retrieved_rules) == 1, "Should retrieve exactly one rule"
            retrieved = retrieved_rules[0]
            
            # Check semantic equivalence
            assert retrieved.id == rule.id, "Rule ID should match"
            assert retrieved.rule.type == rule.type, "Rule type should match"
            assert retrieved.rule.source_text == rule.source_text, "Source text should match"
            assert retrieved.smt_code == smt_code, "SMT code should match"
            
            # Check conclusion
            assert retrieved.rule.conclusion.subject == rule.conclusion.subject
            assert retrieved.rule.conclusion.predicate == rule.conclusion.predicate
            assert retrieved.rule.conclusion.object == rule.conclusion.object
            
            # Check condition if present
            if rule.condition is not None:
                assert retrieved.rule.condition is not None
                assert retrieved.rule.condition.subject == rule.condition.subject
                assert retrieved.rule.condition.predicate == rule.condition.predicate
                assert retrieved.rule.condition.object == rule.condition.object
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(variables=variable_list_strategy(min_vars=1, max_vars=3))
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_multiple_variables_round_trip(self, variables: List[Variable]):
        """
        For any set of variables, after storing to the knowledge base and querying,
        all variables should be retrievable with semantic equivalence.
        
        Feature: smt-guardrails, Property 9: 多变量存储round-trip
        **Validates: Requirements 3.6, 7.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            # Create policy and document
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Store all variables
            for var in variables:
                smt_code = f"(declare-const {var.name} Int)"
                run_async(store.store_variable(
                    policy_id=policy.id,
                    document_id=document.id,
                    variable=var,
                    smt_code=smt_code,
                ))
            
            # Retrieve all variables
            retrieved_vars = run_async(store.get_variables_by_policy(policy.id))
            
            # Verify count
            assert len(retrieved_vars) == len(variables), (
                f"Should retrieve {len(variables)} variables, got {len(retrieved_vars)}"
            )
            
            # Verify all original variables are present
            original_ids = {v.id for v in variables}
            retrieved_ids = {v.id for v in retrieved_vars}
            assert original_ids == retrieved_ids, "All variable IDs should be present"
            
            # Verify each variable's content
            retrieved_by_id = {v.id: v for v in retrieved_vars}
            for original in variables:
                retrieved = retrieved_by_id[original.id]
                assert retrieved.variable.name == original.name
                assert retrieved.variable.type == original.type
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_multiple_rules_round_trip(self, data):
        """
        For any set of rules, after storing to the knowledge base and querying,
        all rules should be retrievable with semantic equivalence.
        
        Feature: smt-guardrails, Property 9: 多规则存储round-trip
        **Validates: Requirements 3.6, 7.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            # Create policy and document
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Generate variables and rules
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=3))
            rules = data.draw(rule_list_strategy(variables, min_rules=1, max_rules=3))
            
            # Store all rules
            for rule in rules:
                smt_code = f"(assert (= {rule.id} true))"
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=document.id,
                    rule=rule,
                    smt_code=smt_code,
                ))
            
            # Retrieve all rules
            retrieved_rules = run_async(store.get_rules_by_policy(policy.id))
            
            # Verify count
            assert len(retrieved_rules) == len(rules), (
                f"Should retrieve {len(rules)} rules, got {len(retrieved_rules)}"
            )
            
            # Verify all original rules are present
            original_ids = {r.id for r in rules}
            retrieved_ids = {r.id for r in retrieved_rules}
            assert original_ids == retrieved_ids, "All rule IDs should be present"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# Property 16: 知识库CRUD一致性
# =============================================================================


class TestProperty16KnowledgeBaseCRUDConsistency:
    """
    Property 16: 知识库CRUD一致性
    
    对于任意知识库操作序列（添加、查询、删除、清空），操作后的状态应与操作语义一致：
    添加后可查询到，删除后查询不到，清空后为空。
    
    **Validates: Requirements 7.2, 7.3, 7.4**
    """


    @given(variable=variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_add_then_query_variable(self, variable: Variable):
        """
        After adding a variable, it should be queryable.
        
        Feature: smt-guardrails, Property 16: 添加变量后可查询
        **Validates: Requirement 7.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Before adding, should be empty
            vars_before = run_async(store.get_variables_by_policy(policy.id))
            assert len(vars_before) == 0, "Should have no variables before adding"
            
            # Add variable
            run_async(store.store_variable(
                policy_id=policy.id,
                document_id=document.id,
                variable=variable,
                smt_code="(declare-const x Int)",
            ))
            
            # After adding, should be queryable
            vars_after = run_async(store.get_variables_by_policy(policy.id))
            assert len(vars_after) == 1, "Should have one variable after adding"
            assert vars_after[0].id == variable.id, "Should find the added variable"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_add_then_query_rule(self, data):
        """
        After adding a rule, it should be queryable.
        
        Feature: smt-guardrails, Property 16: 添加规则后可查询
        **Validates: Requirement 7.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            rule = data.draw(rule_strategy(variables))
            
            # Before adding, should be empty
            rules_before = run_async(store.get_rules_by_policy(policy.id))
            assert len(rules_before) == 0, "Should have no rules before adding"
            
            # Add rule
            run_async(store.store_rule(
                policy_id=policy.id,
                document_id=document.id,
                rule=rule,
                smt_code="(assert true)",
            ))
            
            # After adding, should be queryable
            rules_after = run_async(store.get_rules_by_policy(policy.id))
            assert len(rules_after) == 1, "Should have one rule after adding"
            assert rules_after[0].id == rule.id, "Should find the added rule"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(variable=variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_delete_then_query_variable(self, variable: Variable):
        """
        After deleting a variable, it should not be queryable.
        
        Feature: smt-guardrails, Property 16: 删除变量后查询不到
        **Validates: Requirement 7.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Add variable
            run_async(store.store_variable(
                policy_id=policy.id,
                document_id=document.id,
                variable=variable,
                smt_code="(declare-const x Int)",
            ))
            
            # Verify it exists
            vars_before = run_async(store.get_variables_by_policy(policy.id))
            assert len(vars_before) == 1, "Should have one variable before deleting"
            
            # Delete variable
            run_async(store.delete_variable(variable.id))
            
            # After deleting, should not be queryable
            vars_after = run_async(store.get_variables_by_policy(policy.id))
            assert len(vars_after) == 0, "Should have no variables after deleting"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_delete_then_query_rule(self, data):
        """
        After deleting a rule, it should not be queryable.
        
        Feature: smt-guardrails, Property 16: 删除规则后查询不到
        **Validates: Requirement 7.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            rule = data.draw(rule_strategy(variables))
            
            # Add rule
            run_async(store.store_rule(
                policy_id=policy.id,
                document_id=document.id,
                rule=rule,
                smt_code="(assert true)",
            ))
            
            # Verify it exists
            rules_before = run_async(store.get_rules_by_policy(policy.id))
            assert len(rules_before) == 1, "Should have one rule before deleting"
            
            # Delete rule
            run_async(store.delete_rule(rule.id))
            
            # After deleting, should not be queryable
            rules_after = run_async(store.get_rules_by_policy(policy.id))
            assert len(rules_after) == 0, "Should have no rules after deleting"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_clear_then_query(self, data):
        """
        After clearing all rules and variables, the policy should be empty.
        
        Feature: smt-guardrails, Property 16: 清空后为空
        **Validates: Requirement 7.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Generate and store variables and rules
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=3))
            rules = data.draw(rule_list_strategy(variables, min_rules=1, max_rules=3))
            
            for var in variables:
                run_async(store.store_variable(
                    policy_id=policy.id,
                    document_id=document.id,
                    variable=var,
                    smt_code=f"(declare-const {var.name} Int)",
                ))
            
            for rule in rules:
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=document.id,
                    rule=rule,
                    smt_code="(assert true)",
                ))
            
            # Verify they exist
            vars_before = run_async(store.get_variables_by_policy(policy.id))
            rules_before = run_async(store.get_rules_by_policy(policy.id))
            assert len(vars_before) == len(variables), "Should have all variables before clearing"
            assert len(rules_before) == len(rules), "Should have all rules before clearing"
            
            # Clear all
            run_async(store.clear_policy_rules(policy.id))
            
            # After clearing, should be empty
            vars_after = run_async(store.get_variables_by_policy(policy.id))
            rules_after = run_async(store.get_rules_by_policy(policy.id))
            assert len(vars_after) == 0, "Should have no variables after clearing"
            assert len(rules_after) == 0, "Should have no rules after clearing"
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_add_delete_sequence_consistency(self, data):
        """
        For any sequence of add and delete operations, the final state
        should be consistent with the operations performed.
        
        Feature: smt-guardrails, Property 16: 添加删除序列一致性
        **Validates: Requirements 7.2, 7.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Generate variables
            variables = data.draw(variable_list_strategy(min_vars=2, max_vars=4))
            
            # Track expected state
            expected_ids = set()
            
            # Add all variables
            for var in variables:
                run_async(store.store_variable(
                    policy_id=policy.id,
                    document_id=document.id,
                    variable=var,
                    smt_code=f"(declare-const {var.name} Int)",
                ))
                expected_ids.add(var.id)
            
            # Randomly select indices to delete (using indices to avoid hashability issues)
            num_to_delete = data.draw(st.integers(min_value=0, max_value=len(variables) - 1))
            indices_to_delete = data.draw(st.lists(
                st.integers(min_value=0, max_value=len(variables) - 1),
                min_size=num_to_delete,
                max_size=num_to_delete,
                unique=True,
            ))
            
            for idx in indices_to_delete:
                var = variables[idx]
                run_async(store.delete_variable(var.id))
                expected_ids.discard(var.id)
            
            # Verify final state
            final_vars = run_async(store.get_variables_by_policy(policy.id))
            actual_ids = {v.id for v in final_vars}
            
            assert actual_ids == expected_ids, (
                f"Final state should match expected.\n"
                f"Expected: {expected_ids}\n"
                f"Actual: {actual_ids}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_rule_add_delete_sequence_consistency(self, data):
        """
        For any sequence of add and delete operations on rules, the final state
        should be consistent with the operations performed.
        
        Feature: smt-guardrails, Property 16: 规则添加删除序列一致性
        **Validates: Requirements 7.2, 7.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            document = run_async(store.add_document(
                policy_id=policy.id,
                filename="test.txt",
                content="test content",
            ))
            
            # Generate variables and rules
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            rules = data.draw(rule_list_strategy(variables, min_rules=2, max_rules=4))
            
            # Track expected state
            expected_ids = set()
            
            # Add all rules
            for rule in rules:
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=document.id,
                    rule=rule,
                    smt_code="(assert true)",
                ))
                expected_ids.add(rule.id)
            
            # Randomly select indices to delete (using indices to avoid hashability issues)
            num_to_delete = data.draw(st.integers(min_value=0, max_value=len(rules) - 1))
            indices_to_delete = data.draw(st.lists(
                st.integers(min_value=0, max_value=len(rules) - 1),
                min_size=num_to_delete,
                max_size=num_to_delete,
                unique=True,
            ))
            
            for idx in indices_to_delete:
                rule = rules[idx]
                run_async(store.delete_rule(rule.id))
                expected_ids.discard(rule.id)
            
            # Verify final state
            final_rules = run_async(store.get_rules_by_policy(policy.id))
            actual_ids = {r.id for r in final_rules}
            
            assert actual_ids == expected_ids, (
                f"Final state should match expected.\n"
                f"Expected: {expected_ids}\n"
                f"Actual: {actual_ids}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# Property 17: 按文档来源查询正确性
# =============================================================================


class TestProperty17QueryByDocumentSource:
    """
    Property 17: 按文档来源查询正确性
    
    对于任意来自不同文档的规则集合，按文档来源查询应只返回该文档的规则，
    不包含其他文档的规则。
    
    **Validates: Requirement 7.5**
    """


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_rules_from_different_documents_isolated(self, data):
        """
        For any set of rules from different documents, querying by document source
        should only return rules from that document, not rules from other documents.
        
        Feature: smt-guardrails, Property 17: 不同文档规则隔离
        **Validates: Requirement 7.5**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            
            # Create two documents
            doc1 = run_async(store.add_document(
                policy_id=policy.id,
                filename="doc1.txt",
                content="Document 1 content",
            ))
            doc2 = run_async(store.add_document(
                policy_id=policy.id,
                filename="doc2.txt",
                content="Document 2 content",
            ))
            
            # Generate variables and rules for each document
            variables1 = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            variables2 = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            
            rules1 = data.draw(rule_list_strategy(variables1, min_rules=1, max_rules=3))
            rules2 = data.draw(rule_list_strategy(variables2, min_rules=1, max_rules=3))
            
            # Store rules from doc1
            doc1_rule_ids = set()
            for rule in rules1:
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=doc1.id,
                    rule=rule,
                    smt_code="(assert true)",
                ))
                doc1_rule_ids.add(rule.id)
            
            # Store rules from doc2
            doc2_rule_ids = set()
            for rule in rules2:
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=doc2.id,
                    rule=rule,
                    smt_code="(assert true)",
                ))
                doc2_rule_ids.add(rule.id)
            
            # Query by doc1 - should only get doc1 rules
            rules_from_doc1 = run_async(store.get_rules_by_document(doc1.id))
            retrieved_doc1_ids = {r.id for r in rules_from_doc1}
            
            assert retrieved_doc1_ids == doc1_rule_ids, (
                f"Query by doc1 should return only doc1 rules.\n"
                f"Expected: {doc1_rule_ids}\n"
                f"Got: {retrieved_doc1_ids}"
            )
            
            # Verify no doc2 rules in doc1 query
            assert retrieved_doc1_ids.isdisjoint(doc2_rule_ids), (
                "Doc1 query should not contain any doc2 rules"
            )
            
            # Query by doc2 - should only get doc2 rules
            rules_from_doc2 = run_async(store.get_rules_by_document(doc2.id))
            retrieved_doc2_ids = {r.id for r in rules_from_doc2}
            
            assert retrieved_doc2_ids == doc2_rule_ids, (
                f"Query by doc2 should return only doc2 rules.\n"
                f"Expected: {doc2_rule_ids}\n"
                f"Got: {retrieved_doc2_ids}"
            )
            
            # Verify no doc1 rules in doc2 query
            assert retrieved_doc2_ids.isdisjoint(doc1_rule_ids), (
                "Doc2 query should not contain any doc1 rules"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_variables_from_different_documents_isolated(self, data):
        """
        For any set of variables from different documents, querying by document source
        should only return variables from that document, not variables from other documents.
        
        Feature: smt-guardrails, Property 17: 不同文档变量隔离
        **Validates: Requirement 7.5**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            
            # Create two documents
            doc1 = run_async(store.add_document(
                policy_id=policy.id,
                filename="doc1.txt",
                content="Document 1 content",
            ))
            doc2 = run_async(store.add_document(
                policy_id=policy.id,
                filename="doc2.txt",
                content="Document 2 content",
            ))
            
            # Generate variables for each document
            variables1 = data.draw(variable_list_strategy(min_vars=1, max_vars=3))
            variables2 = data.draw(variable_list_strategy(min_vars=1, max_vars=3))
            
            # Store variables from doc1
            doc1_var_ids = set()
            for var in variables1:
                run_async(store.store_variable(
                    policy_id=policy.id,
                    document_id=doc1.id,
                    variable=var,
                    smt_code=f"(declare-const {var.name} Int)",
                ))
                doc1_var_ids.add(var.id)
            
            # Store variables from doc2
            doc2_var_ids = set()
            for var in variables2:
                run_async(store.store_variable(
                    policy_id=policy.id,
                    document_id=doc2.id,
                    variable=var,
                    smt_code=f"(declare-const {var.name} Int)",
                ))
                doc2_var_ids.add(var.id)
            
            # Query by doc1 - should only get doc1 variables
            vars_from_doc1 = run_async(store.get_variables_by_document(doc1.id))
            retrieved_doc1_ids = {v.id for v in vars_from_doc1}
            
            assert retrieved_doc1_ids == doc1_var_ids, (
                f"Query by doc1 should return only doc1 variables.\n"
                f"Expected: {doc1_var_ids}\n"
                f"Got: {retrieved_doc1_ids}"
            )
            
            # Verify no doc2 variables in doc1 query
            assert retrieved_doc1_ids.isdisjoint(doc2_var_ids), (
                "Doc1 query should not contain any doc2 variables"
            )
            
            # Query by doc2 - should only get doc2 variables
            vars_from_doc2 = run_async(store.get_variables_by_document(doc2.id))
            retrieved_doc2_ids = {v.id for v in vars_from_doc2}
            
            assert retrieved_doc2_ids == doc2_var_ids, (
                f"Query by doc2 should return only doc2 variables.\n"
                f"Expected: {doc2_var_ids}\n"
                f"Got: {retrieved_doc2_ids}"
            )
            
            # Verify no doc1 variables in doc2 query
            assert retrieved_doc2_ids.isdisjoint(doc1_var_ids), (
                "Doc2 query should not contain any doc1 variables"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_multiple_documents_query_isolation(self, data):
        """
        For any number of documents with rules, querying by each document source
        should return exactly the rules from that document.
        
        Feature: smt-guardrails, Property 17: 多文档查询隔离
        **Validates: Requirement 7.5**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            
            # Create 2-4 documents
            num_docs = data.draw(st.integers(min_value=2, max_value=4))
            documents = []
            for i in range(num_docs):
                doc = run_async(store.add_document(
                    policy_id=policy.id,
                    filename=f"doc{i}.txt",
                    content=f"Document {i} content",
                ))
                documents.append(doc)
            
            # Track rules per document
            rules_by_doc = {}
            
            # Generate and store rules for each document
            for doc in documents:
                variables = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
                rules = data.draw(rule_list_strategy(variables, min_rules=1, max_rules=2))
                
                rules_by_doc[doc.id] = set()
                for rule in rules:
                    run_async(store.store_rule(
                        policy_id=policy.id,
                        document_id=doc.id,
                        rule=rule,
                        smt_code="(assert true)",
                    ))
                    rules_by_doc[doc.id].add(rule.id)
            
            # Verify each document query returns only its rules
            for doc in documents:
                retrieved_rules = run_async(store.get_rules_by_document(doc.id))
                retrieved_ids = {r.id for r in retrieved_rules}
                expected_ids = rules_by_doc[doc.id]
                
                assert retrieved_ids == expected_ids, (
                    f"Query for doc {doc.id} should return exactly its rules.\n"
                    f"Expected: {expected_ids}\n"
                    f"Got: {retrieved_ids}"
                )
                
                # Verify no rules from other documents
                for other_doc in documents:
                    if other_doc.id != doc.id:
                        other_ids = rules_by_doc[other_doc.id]
                        assert retrieved_ids.isdisjoint(other_ids), (
                            f"Query for doc {doc.id} should not contain rules from doc {other_doc.id}"
                        )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_query_nonexistent_document_returns_empty(self, data):
        """
        Querying by a non-existent document ID should return an empty list.
        
        Feature: smt-guardrails, Property 17: 查询不存在文档返回空
        **Validates: Requirement 7.5**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            doc = run_async(store.add_document(
                policy_id=policy.id,
                filename="doc.txt",
                content="content",
            ))
            
            # Store some rules
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            rules = data.draw(rule_list_strategy(variables, min_rules=1, max_rules=2))
            
            for rule in rules:
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=doc.id,
                    rule=rule,
                    smt_code="(assert true)",
                ))
            
            # Query by non-existent document ID
            nonexistent_id = str(uuid.uuid4())
            rules_from_nonexistent = run_async(store.get_rules_by_document(nonexistent_id))
            
            assert len(rules_from_nonexistent) == 0, (
                "Query by non-existent document should return empty list"
            )
            
            # Same for variables
            vars_from_nonexistent = run_async(store.get_variables_by_document(nonexistent_id))
            assert len(vars_from_nonexistent) == 0, (
                "Query by non-existent document should return empty list for variables"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(data=st.data())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_document_query_after_delete_returns_empty(self, data):
        """
        After deleting a document, querying by that document ID should return empty.
        
        Feature: smt-guardrails, Property 17: 删除文档后查询返回空
        **Validates: Requirement 7.5**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            store = PolicyStore(data_dir=temp_dir)
            
            policy = run_async(store.create_policy(name="Test Policy"))
            doc = run_async(store.add_document(
                policy_id=policy.id,
                filename="doc.txt",
                content="content",
            ))
            
            # Store some rules and variables
            variables = data.draw(variable_list_strategy(min_vars=1, max_vars=2))
            rules = data.draw(rule_list_strategy(variables, min_rules=1, max_rules=2))
            
            for var in variables:
                run_async(store.store_variable(
                    policy_id=policy.id,
                    document_id=doc.id,
                    variable=var,
                    smt_code=f"(declare-const {var.name} Int)",
                ))
            
            for rule in rules:
                run_async(store.store_rule(
                    policy_id=policy.id,
                    document_id=doc.id,
                    rule=rule,
                    smt_code="(assert true)",
                ))
            
            # Verify they exist before deletion
            rules_before = run_async(store.get_rules_by_document(doc.id))
            vars_before = run_async(store.get_variables_by_document(doc.id))
            assert len(rules_before) > 0, "Should have rules before deletion"
            assert len(vars_before) > 0, "Should have variables before deletion"
            
            # Delete document (cascade deletes rules and variables)
            doc_id = doc.id
            run_async(store.delete_document(policy.id, doc_id))
            
            # Query by deleted document ID should return empty
            rules_after = run_async(store.get_rules_by_document(doc_id))
            vars_after = run_async(store.get_variables_by_document(doc_id))
            
            assert len(rules_after) == 0, (
                "Query by deleted document should return empty for rules"
            )
            assert len(vars_after) == 0, (
                "Query by deleted document should return empty for variables"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
