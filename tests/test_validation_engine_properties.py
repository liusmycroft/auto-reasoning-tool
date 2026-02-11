"""
Property-based tests for ValidationEngine.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the ValidationEngine class.

**Validates: Requirements 5.2, 5.3, 5.4, 6.2, 6.4**
"""

import uuid
from typing import List

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.validation_engine import ValidationEngine, ValidationEngineError
from src.core.models import (
    AnalysisResult,
    ComparisonOperator,
    Conclusion,
    Condition,
    EnumOption,
    Rule,
    RuleType,
    SMTCode,
    SolverResult,
    SolverResultType,
    SourceLocation,
    ValidationOptions,
    ValidationStatus,
    Variable,
    VariableAssignment,
    VariableType,
)


# =============================================================================
# Strategies for generating test data
# =============================================================================

identifier_strategy = st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,10}", fullmatch=True)


def make_source_location() -> SourceLocation:
    """Create a simple source location."""
    return SourceLocation(
        document_id="doc_1",
        section_index=0,
        line_number=0,
    )


@st.composite
def int_variable_strategy(draw):
    """Generate an INT type variable."""
    name = draw(identifier_strategy)
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.INT,
        description=f"Integer variable {name}",
        source_text=f"{name}: integer",
        source_location=make_source_location(),
    )


@st.composite
def bool_variable_strategy(draw):
    """Generate a BOOL type variable."""
    name = draw(identifier_strategy)
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.BOOL,
        description=f"Boolean variable {name}",
        source_text=f"{name}: boolean",
        source_location=make_source_location(),
    )


@st.composite
def variable_assignment_strategy(draw, variable: Variable):
    """Generate a variable assignment for a given variable."""
    if variable.type == VariableType.INT:
        value = draw(st.integers(min_value=-100, max_value=100))
    elif variable.type == VariableType.BOOL:
        value = draw(st.booleans())
    elif variable.type == VariableType.NUMBER:
        value = draw(st.floats(min_value=-100.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    else:
        value = draw(st.text(min_size=1, max_size=10))
    
    confidence = draw(st.floats(min_value=0.5, max_value=1.0))
    
    return VariableAssignment(
        variable_id=variable.id,
        variable_name=variable.name,
        value=value,
        confidence=confidence,
        source_text=f"{variable.name} is {value}",
        explanation=f"Assigned {value} to {variable.name}",
    )


@st.composite
def constraint_rule_strategy(draw, variable: Variable):
    """Generate a constraint rule for a given variable."""
    if variable.type == VariableType.INT:
        threshold = draw(st.integers(min_value=-50, max_value=50))
        operator = draw(st.sampled_from([
            ComparisonOperator.GT, ComparisonOperator.LT,
            ComparisonOperator.GE, ComparisonOperator.LE,
        ]))
    elif variable.type == VariableType.BOOL:
        threshold = draw(st.booleans())
        operator = ComparisonOperator.EQ
    else:
        threshold = 0
        operator = ComparisonOperator.EQ
    
    return Rule(
        id=str(uuid.uuid4()),
        type=RuleType.CONSTRAINT,
        condition=None,
        conclusion=Conclusion(
            subject=variable.name,
            predicate="value",
            object=threshold,
            operator=operator,
        ),
        source_text=f"{variable.name} {operator.value} {threshold}",
        source_location=make_source_location(),
        referenced_variables=[variable.name],
    )


@st.composite
def solver_result_strategy(draw):
    """Generate a solver result."""
    result_type = draw(st.sampled_from([
        SolverResultType.SAT,
        SolverResultType.UNSAT,
        SolverResultType.UNKNOWN,
    ]))
    
    if result_type == SolverResultType.SAT:
        return SolverResult(type=result_type, model="(define-fun x () Int 5)")
    elif result_type == SolverResultType.UNSAT:
        return SolverResult(type=result_type, unsat_core=["__track_0"])
    else:
        reason = draw(st.sampled_from(["timeout", "unknown", "complex"]))
        return SolverResult(type=result_type, reason=reason)


# =============================================================================
# Property Tests
# =============================================================================


class TestProperty11SolverResultMappingConsistency:
    """
    Property 11: 求解器结果映射一致性
    
    对于任意验证请求，当SMT求解器返回SAT时验证结果为VALID或SATISFIABLE，
    返回UNSAT时为INVALID，返回UNKNOWN时为相应的UNKNOWN状态。
    
    **Validates: Requirements 5.2, 5.3, 5.4**
    """

    @given(
        confidence=st.floats(min_value=0.0, max_value=1.0),
        threshold=st.floats(min_value=0.0, max_value=1.0),
    )
    @settings(max_examples=100)
    def test_sat_maps_to_valid_or_satisfiable(self, confidence: float, threshold: float):
        """
        When solver returns SAT, status should be VALID (if confidence >= threshold)
        or SATISFIABLE (if confidence < threshold).
        
        Feature: smt-guardrails, Property 11: SAT result mapping
        """
        engine = ValidationEngine()
        solver_result = SolverResult(type=SolverResultType.SAT, model="")
        
        status = engine._map_solver_result_to_status(solver_result, confidence, threshold)
        
        if confidence >= threshold:
            assert status == ValidationStatus.VALID, (
                f"SAT with confidence {confidence} >= threshold {threshold} "
                f"should map to VALID, got {status}"
            )
        else:
            assert status == ValidationStatus.SATISFIABLE, (
                f"SAT with confidence {confidence} < threshold {threshold} "
                f"should map to SATISFIABLE, got {status}"
            )

    @given(
        confidence=st.floats(min_value=0.0, max_value=1.0),
        threshold=st.floats(min_value=0.0, max_value=1.0),
    )
    @settings(max_examples=100)
    def test_unsat_maps_to_invalid(self, confidence: float, threshold: float):
        """
        When solver returns UNSAT, status should always be INVALID
        regardless of confidence.
        
        Feature: smt-guardrails, Property 11: UNSAT result mapping
        """
        engine = ValidationEngine()
        solver_result = SolverResult(type=SolverResultType.UNSAT, unsat_core=[])
        
        status = engine._map_solver_result_to_status(solver_result, confidence, threshold)
        
        assert status == ValidationStatus.INVALID, (
            f"UNSAT should always map to INVALID, got {status}"
        )

    @given(
        confidence=st.floats(min_value=0.0, max_value=1.0),
        threshold=st.floats(min_value=0.0, max_value=1.0),
    )
    @settings(max_examples=100)
    def test_unknown_timeout_maps_to_too_complex(self, confidence: float, threshold: float):
        """
        When solver returns UNKNOWN with timeout reason, status should be TOO_COMPLEX.
        
        Feature: smt-guardrails, Property 11: UNKNOWN timeout mapping
        """
        engine = ValidationEngine()
        solver_result = SolverResult(type=SolverResultType.UNKNOWN, reason="timeout")
        
        status = engine._map_solver_result_to_status(solver_result, confidence, threshold)
        
        assert status == ValidationStatus.TOO_COMPLEX, (
            f"UNKNOWN with timeout should map to TOO_COMPLEX, got {status}"
        )

    @given(
        confidence=st.floats(min_value=0.0, max_value=1.0),
        threshold=st.floats(min_value=0.0, max_value=1.0),
    )
    @settings(max_examples=100)
    def test_unknown_generic_maps_to_translation_ambiguous(self, confidence: float, threshold: float):
        """
        When solver returns UNKNOWN with generic reason, status should be TRANSLATION_AMBIGUOUS.
        
        Feature: smt-guardrails, Property 11: UNKNOWN generic mapping
        """
        engine = ValidationEngine()
        solver_result = SolverResult(type=SolverResultType.UNKNOWN, reason="unknown reason")
        
        status = engine._map_solver_result_to_status(solver_result, confidence, threshold)
        
        assert status == ValidationStatus.TRANSLATION_AMBIGUOUS, (
            f"UNKNOWN with generic reason should map to TRANSLATION_AMBIGUOUS, got {status}"
        )

    @given(solver_result=solver_result_strategy())
    @settings(max_examples=100)
    def test_all_solver_results_map_to_valid_status(self, solver_result: SolverResult):
        """
        Any solver result should map to a valid ValidationStatus.
        
        Feature: smt-guardrails, Property 11: All results map to valid status
        """
        engine = ValidationEngine()
        
        status = engine._map_solver_result_to_status(solver_result, 0.8, 0.8)
        
        assert status in ValidationStatus, (
            f"Solver result {solver_result.type} should map to a valid status, got {status}"
        )


class TestProperty12ContradictionDetection:
    """
    Property 12: 矛盾陈述检测
    
    对于任意与策略规则矛盾的LLM回答陈述，验证引擎应返回INVALID状态。
    
    **Validates: Requirements 5.2, 6.2**
    """

    @given(int_var=int_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_contradicting_int_constraint_returns_invalid(self, int_var: Variable):
        """
        When an answer contradicts an integer constraint rule,
        validation should return INVALID.
        
        Feature: smt-guardrails, Property 12: Integer constraint contradiction
        """
        engine = ValidationEngine()
        
        # Create a rule: x > 10
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=int_var.name,
                predicate="value",
                object=10,
                operator=ComparisonOperator.GT,
            ),
            source_text=f"{int_var.name} > 10",
            source_location=make_source_location(),
            referenced_variables=[int_var.name],
        )
        
        # Create an assignment that contradicts: x = 5 (which is not > 10)
        assignment = VariableAssignment(
            variable_id=int_var.id,
            variable_name=int_var.name,
            value=5,
            confidence=0.9,
            source_text=f"{int_var.name} is 5",
            explanation=f"Assigned 5 to {int_var.name}",
        )
        
        # Create SMT code
        var_name = int_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Int)"],
            assertions=[f"(assert (> {var_name} 10))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} 5))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{int_var.name} is 5",
        )
        
        assert result.status == ValidationStatus.INVALID, (
            f"Contradicting constraint should return INVALID, got {result.status}"
        )

    @given(bool_var=bool_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_contradicting_bool_constraint_returns_invalid(self, bool_var: Variable):
        """
        When an answer contradicts a boolean constraint rule,
        validation should return INVALID.
        
        Feature: smt-guardrails, Property 12: Boolean constraint contradiction
        """
        engine = ValidationEngine()
        
        # Create a rule: x = true
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=bool_var.name,
                predicate="value",
                object=True,
                operator=ComparisonOperator.EQ,
            ),
            source_text=f"{bool_var.name} must be true",
            source_location=make_source_location(),
            referenced_variables=[bool_var.name],
        )
        
        # Create an assignment that contradicts: x = false
        assignment = VariableAssignment(
            variable_id=bool_var.id,
            variable_name=bool_var.name,
            value=False,
            confidence=0.9,
            source_text=f"{bool_var.name} is false",
            explanation=f"Assigned false to {bool_var.name}",
        )
        
        # Create SMT code
        var_name = bool_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Bool)"],
            assertions=[f"(assert (= {var_name} true))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} false))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{bool_var.name} is false",
        )
        
        assert result.status == ValidationStatus.INVALID, (
            f"Contradicting boolean constraint should return INVALID, got {result.status}"
        )

    @given(int_var=int_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_invalid_result_has_violated_rules(self, int_var: Variable):
        """
        When validation returns INVALID, there should be violated rules.
        
        Feature: smt-guardrails, Property 12: INVALID has violated rules
        """
        engine = ValidationEngine()
        
        # Create a contradicting scenario
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=int_var.name,
                predicate="value",
                object=100,
                operator=ComparisonOperator.GT,
            ),
            source_text=f"{int_var.name} > 100",
            source_location=make_source_location(),
            referenced_variables=[int_var.name],
        )
        
        assignment = VariableAssignment(
            variable_id=int_var.id,
            variable_name=int_var.name,
            value=50,
            confidence=0.9,
            source_text=f"{int_var.name} is 50",
            explanation=f"Assigned 50 to {int_var.name}",
        )
        
        var_name = int_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Int)"],
            assertions=[f"(assert (> {var_name} 100))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} 50))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{int_var.name} is 50",
        )
        
        if result.status == ValidationStatus.INVALID:
            assert len(result.violated_rules) > 0, (
                "INVALID result should have at least one violated rule"
            )


class TestProperty13RuleComplianceVerification:
    """
    Property 13: 符合规则验证
    
    对于任意完全符合策略规则的LLM回答，验证引擎应返回VALID状态。
    
    **Validates: Requirements 5.3, 6.4**
    """

    @given(int_var=int_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_compliant_int_constraint_returns_valid(self, int_var: Variable):
        """
        When an answer complies with an integer constraint rule,
        validation should return VALID.
        
        Feature: smt-guardrails, Property 13: Integer constraint compliance
        """
        engine = ValidationEngine()
        
        # Create a rule: x > 0
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=int_var.name,
                predicate="value",
                object=0,
                operator=ComparisonOperator.GT,
            ),
            source_text=f"{int_var.name} > 0",
            source_location=make_source_location(),
            referenced_variables=[int_var.name],
        )
        
        # Create an assignment that complies: x = 10 (which is > 0)
        assignment = VariableAssignment(
            variable_id=int_var.id,
            variable_name=int_var.name,
            value=10,
            confidence=0.9,
            source_text=f"{int_var.name} is 10",
            explanation=f"Assigned 10 to {int_var.name}",
        )
        
        # Create SMT code
        var_name = int_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Int)"],
            assertions=[f"(assert (> {var_name} 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} 10))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{int_var.name} is 10",
        )
        
        assert result.status == ValidationStatus.VALID, (
            f"Compliant constraint should return VALID, got {result.status}"
        )

    @given(bool_var=bool_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_compliant_bool_constraint_returns_valid(self, bool_var: Variable):
        """
        When an answer complies with a boolean constraint rule,
        validation should return VALID.
        
        Feature: smt-guardrails, Property 13: Boolean constraint compliance
        """
        engine = ValidationEngine()
        
        # Create a rule: x = true
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=bool_var.name,
                predicate="value",
                object=True,
                operator=ComparisonOperator.EQ,
            ),
            source_text=f"{bool_var.name} must be true",
            source_location=make_source_location(),
            referenced_variables=[bool_var.name],
        )
        
        # Create an assignment that complies: x = true
        assignment = VariableAssignment(
            variable_id=bool_var.id,
            variable_name=bool_var.name,
            value=True,
            confidence=0.9,
            source_text=f"{bool_var.name} is true",
            explanation=f"Assigned true to {bool_var.name}",
        )
        
        # Create SMT code
        var_name = bool_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Bool)"],
            assertions=[f"(assert (= {var_name} true))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} true))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{bool_var.name} is true",
        )
        
        assert result.status == ValidationStatus.VALID, (
            f"Compliant boolean constraint should return VALID, got {result.status}"
        )

    @given(int_var=int_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_valid_result_has_no_violated_rules(self, int_var: Variable):
        """
        When validation returns VALID, there should be no violated rules.
        
        Feature: smt-guardrails, Property 13: VALID has no violated rules
        """
        engine = ValidationEngine()
        
        # Create a compliant scenario
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=int_var.name,
                predicate="value",
                object=0,
                operator=ComparisonOperator.GE,
            ),
            source_text=f"{int_var.name} >= 0",
            source_location=make_source_location(),
            referenced_variables=[int_var.name],
        )
        
        assignment = VariableAssignment(
            variable_id=int_var.id,
            variable_name=int_var.name,
            value=100,
            confidence=0.9,
            source_text=f"{int_var.name} is 100",
            explanation=f"Assigned 100 to {int_var.name}",
        )
        
        var_name = int_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Int)"],
            assertions=[f"(assert (>= {var_name} 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} 100))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{int_var.name} is 100",
        )
        
        if result.status == ValidationStatus.VALID:
            assert len(result.violated_rules) == 0, (
                "VALID result should have no violated rules"
            )
            assert len(result.hallucinated_statements) == 0, (
                "VALID result should have no hallucinated statements"
            )

    def test_no_assignments_returns_no_translations(self):
        """
        When there are no variable assignments, status should be NO_TRANSLATIONS.
        
        Feature: smt-guardrails, Property 13: No translations case
        """
        engine = ValidationEngine()
        
        policy_smt = SMTCode(
            declarations=["(declare-const x Int)"],
            assertions=["(assert (> x 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[],
            smt_assertions=[],
            unrecognized_parts=["some unrecognized text"],
            overall_confidence=0.0,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="some unrecognized text",
        )
        
        assert result.status == ValidationStatus.NO_TRANSLATIONS, (
            f"No assignments should return NO_TRANSLATIONS, got {result.status}"
        )

    @given(int_var=int_variable_strategy())
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_valid_result_has_findings(self, int_var: Variable):
        """
        When validation returns VALID, there should be findings for each assignment.
        
        Feature: smt-guardrails, Property 13: VALID has findings
        """
        engine = ValidationEngine()
        
        rule = Rule(
            id=str(uuid.uuid4()),
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject=int_var.name,
                predicate="value",
                object=0,
                operator=ComparisonOperator.GE,
            ),
            source_text=f"{int_var.name} >= 0",
            source_location=make_source_location(),
            referenced_variables=[int_var.name],
        )
        
        assignment = VariableAssignment(
            variable_id=int_var.id,
            variable_name=int_var.name,
            value=50,
            confidence=0.9,
            source_text=f"{int_var.name} is 50",
            explanation=f"Assigned 50 to {int_var.name}",
        )
        
        var_name = int_var.name
        policy_smt = SMTCode(
            declarations=[f"(declare-const {var_name} Int)"],
            assertions=[f"(assert (>= {var_name} 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=[f"(assert (= {var_name} 50))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer=f"{int_var.name} is 50",
        )
        
        if result.status == ValidationStatus.VALID:
            assert len(result.findings) == len(analysis_result.assignments), (
                f"VALID result should have {len(analysis_result.assignments)} findings, "
                f"got {len(result.findings)}"
            )
