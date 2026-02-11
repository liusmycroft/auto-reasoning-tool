"""
Unit tests for ValidationEngine.

This module contains unit tests to verify specific behaviors and edge cases
of the ValidationEngine class.

**Validates: Requirements 6.5, 6.6, 6.7, 6.8, 6.9, 6.10**
"""

import uuid
from datetime import datetime

import pytest

from src.core.validation_engine import ValidationEngine, ValidationEngineError
from src.core.models import (
    AnalysisResult,
    ComparisonOperator,
    Conclusion,
    Condition,
    Rule,
    RuleType,
    SMTCode,
    SourceLocation,
    ValidationOptions,
    ValidationStatus,
    Variable,
    VariableAssignment,
    VariableType,
)


def make_source_location() -> SourceLocation:
    """Create a simple source location."""
    return SourceLocation(
        document_id="doc_1",
        section_index=0,
        line_number=0,
    )


def make_int_variable(name: str) -> Variable:
    """Create an integer variable."""
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.INT,
        description=f"Integer variable {name}",
        source_text=f"{name}: integer",
        source_location=make_source_location(),
    )


def make_bool_variable(name: str) -> Variable:
    """Create a boolean variable."""
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.BOOL,
        description=f"Boolean variable {name}",
        source_text=f"{name}: boolean",
        source_location=make_source_location(),
    )


class TestInvalidResultCompleteness:
    """
    Tests for INVALID result completeness.
    
    **Validates: Requirements 6.5, 6.6, 6.7**
    """

    def test_invalid_result_contains_violated_rules_list(self):
        """
        When validation result is INVALID, it should contain a list of
        violated rules with explanations.
        
        **Validates: Requirement 6.5**
        """
        engine = ValidationEngine()
        var = make_int_variable("age")
        
        # Rule: age > 18
        rule = Rule(
            id="rule_1",
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject="age",
                predicate="value",
                object=18,
                operator=ComparisonOperator.GT,
            ),
            source_text="age must be greater than 18",
            source_location=make_source_location(),
            referenced_variables=["age"],
        )
        
        # Assignment: age = 15 (violates rule)
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="age",
            value=15,
            confidence=0.9,
            source_text="age is 15",
            explanation="Assigned 15 to age",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const age Int)"],
            assertions=["(assert (> age 18))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= age 15))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer="age is 15",
        )
        
        assert result.status == ValidationStatus.INVALID
        assert len(result.violated_rules) > 0, "INVALID result should have violated rules"
        
        # Check violated rule has required fields
        violated_rule = result.violated_rules[0]
        assert violated_rule.rule_id, "Violated rule should have rule_id"
        assert violated_rule.rule_text, "Violated rule should have rule_text"
        assert violated_rule.explanation, "Violated rule should have explanation"
        assert violated_rule.grounding_source, "Violated rule should have grounding_source"

    def test_invalid_result_identifies_hallucinated_statements(self):
        """
        When validation result is INVALID, it should identify which
        statements are hallucinations.
        
        **Validates: Requirement 6.6**
        """
        engine = ValidationEngine()
        var = make_bool_variable("is_employee")
        
        # Rule: is_employee = true
        rule = Rule(
            id="rule_1",
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject="is_employee",
                predicate="value",
                object=True,
                operator=ComparisonOperator.EQ,
            ),
            source_text="must be an employee",
            source_location=make_source_location(),
            referenced_variables=["is_employee"],
        )
        
        # Assignment: is_employee = false (contradicts rule - hallucination)
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="is_employee",
            value=False,
            confidence=0.9,
            source_text="not an employee",
            explanation="Assigned false to is_employee",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const is_employee Bool)"],
            assertions=["(assert (= is_employee true))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= is_employee false))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer="not an employee",
        )
        
        assert result.status == ValidationStatus.INVALID
        assert len(result.hallucinated_statements) > 0, (
            "INVALID result should identify hallucinated statements"
        )
        
        # Check hallucinated statement has required fields
        hallucination = result.hallucinated_statements[0]
        assert hallucination.statement_text, "Hallucination should have statement_text"
        assert hallucination.reason, "Hallucination should have reason"

    def test_invalid_result_provides_grounding_source_reference(self):
        """
        When validation result is INVALID, it should provide related
        grounding source references for comparison.
        
        **Validates: Requirement 6.7**
        """
        engine = ValidationEngine()
        var = make_int_variable("salary")
        
        # Rule: salary >= 50000
        rule = Rule(
            id="rule_1",
            type=RuleType.CONSTRAINT,
            condition=None,
            conclusion=Conclusion(
                subject="salary",
                predicate="value",
                object=50000,
                operator=ComparisonOperator.GE,
            ),
            source_text="minimum salary is 50000",
            source_location=make_source_location(),
            referenced_variables=["salary"],
        )
        
        # Assignment: salary = 30000 (violates rule)
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="salary",
            value=30000,
            confidence=0.9,
            source_text="salary is 30000",
            explanation="Assigned 30000 to salary",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const salary Int)"],
            assertions=["(assert (>= salary 50000))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= salary 30000))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[rule],
            analysis_result=analysis_result,
            original_answer="salary is 30000",
        )
        
        assert result.status == ValidationStatus.INVALID
        
        # Check that violated rules have grounding source
        for violated_rule in result.violated_rules:
            assert violated_rule.grounding_source, (
                "Violated rule should have grounding_source reference"
            )
        
        # Check that hallucinations have related grounding source
        for hallucination in result.hallucinated_statements:
            assert hallucination.related_grounding_source is not None, (
                "Hallucination should have related_grounding_source"
            )


class TestValidationResultMetadataCompleteness:
    """
    Tests for validation result metadata completeness.
    
    **Validates: Requirements 6.8, 6.9, 6.10**
    """

    def test_unknown_result_explains_reason(self):
        """
        When validation result is UNKNOWN-like status, it should explain
        the specific reason why it couldn't be determined.
        
        **Validates: Requirement 6.8**
        """
        engine = ValidationEngine()
        
        # Test NO_TRANSLATIONS case
        policy_smt = SMTCode(
            declarations=["(declare-const x Int)"],
            assertions=["(assert (> x 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[],
            smt_assertions=[],
            unrecognized_parts=["unrelated text"],
            overall_confidence=0.0,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="unrelated text",
        )
        
        assert result.status == ValidationStatus.NO_TRANSLATIONS
        assert result.explanation, "Result should have explanation"
        assert "unrelated" in result.explanation.lower() or "translation" in result.explanation.lower(), (
            "Explanation should mention why no translations were possible"
        )

    def test_result_contains_original_answer(self):
        """
        Validation result should contain the original answer content.
        
        **Validates: Requirement 6.9**
        """
        engine = ValidationEngine()
        var = make_int_variable("count")
        
        original_answer = "The count is 42"
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="count",
            value=42,
            confidence=0.9,
            source_text="count is 42",
            explanation="Assigned 42 to count",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const count Int)"],
            assertions=["(assert (> count 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= count 42))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer=original_answer,
        )
        
        assert result.original_answer == original_answer, (
            "Result should contain the original answer"
        )

    def test_result_contains_policy_identifier(self):
        """
        Validation result should contain the policy identifier used.
        
        **Validates: Requirement 6.9**
        """
        engine = ValidationEngine()
        var = make_int_variable("value")
        
        policy_id = "policy_123"
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="value",
            value=10,
            confidence=0.9,
            source_text="value is 10",
            explanation="Assigned 10 to value",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const value Int)"],
            assertions=[],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= value 10))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id=policy_id,
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="value is 10",
        )
        
        assert result.policy_id == policy_id, (
            "Result should contain the policy identifier"
        )

    def test_result_contains_timestamp(self):
        """
        Validation result should contain a validation timestamp.
        
        **Validates: Requirement 6.9**
        """
        engine = ValidationEngine()
        var = make_int_variable("x")
        
        before_time = datetime.now()
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="x",
            value=5,
            confidence=0.9,
            source_text="x is 5",
            explanation="Assigned 5 to x",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const x Int)"],
            assertions=[],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= x 5))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="x is 5",
        )
        
        after_time = datetime.now()
        
        assert result.timestamp is not None, "Result should have timestamp"
        assert before_time <= result.timestamp <= after_time, (
            "Timestamp should be within the validation time window"
        )

    def test_result_contains_execution_time(self):
        """
        Validation result should contain execution time in milliseconds.
        
        **Validates: Requirement 6.9**
        """
        engine = ValidationEngine()
        var = make_int_variable("y")
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="y",
            value=100,
            confidence=0.9,
            source_text="y is 100",
            explanation="Assigned 100 to y",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const y Int)"],
            assertions=[],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= y 100))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="y is 100",
        )
        
        assert result.execution_time_ms >= 0, (
            "Result should have non-negative execution time"
        )

    def test_detailed_mode_includes_smt_output(self):
        """
        When detailed mode is requested, result should include SMT solver
        raw output.
        
        **Validates: Requirement 6.10**
        """
        engine = ValidationEngine()
        var = make_int_variable("z")
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="z",
            value=50,
            confidence=0.9,
            source_text="z is 50",
            explanation="Assigned 50 to z",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const z Int)"],
            assertions=["(assert (> z 0))"],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= z 50))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        options = ValidationOptions(
            timeout_ms=30000,
            include_debug_info=True,
            confidence_threshold=0.8,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="z is 50",
            options=options,
        )
        
        assert result.debug_info is not None, (
            "Detailed mode should include debug_info"
        )
        assert result.debug_info.smt_input, (
            "Debug info should include SMT input"
        )
        assert result.debug_info.smt_output, (
            "Debug info should include SMT output"
        )
        assert result.debug_info.solver_version, (
            "Debug info should include solver version"
        )

    def test_non_detailed_mode_excludes_debug_info(self):
        """
        When detailed mode is not requested, result should not include
        debug info.
        
        **Validates: Requirement 6.10**
        """
        engine = ValidationEngine()
        var = make_int_variable("w")
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="w",
            value=25,
            confidence=0.9,
            source_text="w is 25",
            explanation="Assigned 25 to w",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const w Int)"],
            assertions=[],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= w 25))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        options = ValidationOptions(
            timeout_ms=30000,
            include_debug_info=False,
            confidence_threshold=0.8,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="w is 25",
            options=options,
        )
        
        assert result.debug_info is None, (
            "Non-detailed mode should not include debug_info"
        )

    def test_result_contains_confidence_threshold(self):
        """
        Validation result should contain the confidence threshold used.
        
        **Validates: Requirement 6.9**
        """
        engine = ValidationEngine()
        var = make_int_variable("n")
        
        assignment = VariableAssignment(
            variable_id=var.id,
            variable_name="n",
            value=7,
            confidence=0.9,
            source_text="n is 7",
            explanation="Assigned 7 to n",
        )
        
        policy_smt = SMTCode(
            declarations=["(declare-const n Int)"],
            assertions=[],
            full_code="",
        )
        
        analysis_result = AnalysisResult(
            assignments=[assignment],
            smt_assertions=["(assert (= n 7))"],
            unrecognized_parts=[],
            overall_confidence=0.9,
        )
        
        custom_threshold = 0.75
        options = ValidationOptions(
            timeout_ms=30000,
            include_debug_info=False,
            confidence_threshold=custom_threshold,
        )
        
        result = engine.validate_sync(
            policy_id="test_policy",
            policy_smt=policy_smt,
            rules=[],
            analysis_result=analysis_result,
            original_answer="n is 7",
            options=options,
        )
        
        assert result.confidence_threshold == custom_threshold, (
            f"Result should have confidence_threshold {custom_threshold}, "
            f"got {result.confidence_threshold}"
        )


class TestCombineSMT:
    """Tests for the combine_smt method."""

    def test_combine_smt_includes_declarations(self):
        """Combined SMT should include all policy declarations."""
        engine = ValidationEngine()
        
        policy_smt = SMTCode(
            declarations=[
                "(declare-const x Int)",
                "(declare-const y Bool)",
            ],
            assertions=["(assert (> x 0))"],
            full_code="",
        )
        
        answer_assertions = ["(assert (= x 5))"]
        
        combined = engine.combine_smt(policy_smt, answer_assertions)
        
        assert "(declare-const x Int)" in combined
        assert "(declare-const y Bool)" in combined

    def test_combine_smt_includes_policy_assertions(self):
        """Combined SMT should include all policy assertions."""
        engine = ValidationEngine()
        
        policy_smt = SMTCode(
            declarations=["(declare-const x Int)"],
            assertions=[
                "(assert (> x 0))",
                "(assert (< x 100))",
            ],
            full_code="",
        )
        
        answer_assertions = ["(assert (= x 50))"]
        
        combined = engine.combine_smt(policy_smt, answer_assertions)
        
        assert "(assert (> x 0))" in combined
        assert "(assert (< x 100))" in combined

    def test_combine_smt_includes_answer_assertions(self):
        """Combined SMT should include all answer assertions."""
        engine = ValidationEngine()
        
        policy_smt = SMTCode(
            declarations=["(declare-const x Int)"],
            assertions=["(assert (> x 0))"],
            full_code="",
        )
        
        answer_assertions = [
            "(assert (= x 50))",
            "(assert (= y true))",
        ]
        
        combined = engine.combine_smt(policy_smt, answer_assertions)
        
        assert "(assert (= x 50))" in combined
        assert "(assert (= y true))" in combined

    def test_combine_smt_includes_check_sat(self):
        """Combined SMT should include check-sat command."""
        engine = ValidationEngine()
        
        policy_smt = SMTCode(
            declarations=["(declare-const x Int)"],
            assertions=["(assert (> x 0))"],
            full_code="",
        )
        
        answer_assertions = ["(assert (= x 5))"]
        
        combined = engine.combine_smt(policy_smt, answer_assertions)
        
        assert "(check-sat)" in combined


class TestGenerateFindings:
    """Tests for the generate_findings method."""

    def test_findings_count_matches_assignments(self):
        """Number of findings should match number of assignments."""
        engine = ValidationEngine()
        
        from src.core.models import SolverResult, SolverResultType
        
        assignments = [
            VariableAssignment(
                variable_id="1",
                variable_name="x",
                value=10,
                confidence=0.9,
                source_text="x is 10",
                explanation="Assigned 10 to x",
            ),
            VariableAssignment(
                variable_id="2",
                variable_name="y",
                value=20,
                confidence=0.8,
                source_text="y is 20",
                explanation="Assigned 20 to y",
            ),
        ]
        
        solver_result = SolverResult(type=SolverResultType.SAT, model="")
        
        findings = engine.generate_findings(
            assignments=assignments,
            solver_result=solver_result,
            rules=[],
            status=ValidationStatus.VALID,
        )
        
        assert len(findings) == len(assignments), (
            f"Expected {len(assignments)} findings, got {len(findings)}"
        )

    def test_findings_have_required_fields(self):
        """Each finding should have all required fields."""
        engine = ValidationEngine()
        
        from src.core.models import SolverResult, SolverResultType
        
        assignment = VariableAssignment(
            variable_id="1",
            variable_name="x",
            value=10,
            confidence=0.85,
            source_text="x is 10",
            explanation="Assigned 10 to x",
        )
        
        solver_result = SolverResult(type=SolverResultType.SAT, model="")
        
        findings = engine.generate_findings(
            assignments=[assignment],
            solver_result=solver_result,
            rules=[],
            status=ValidationStatus.VALID,
        )
        
        assert len(findings) == 1
        finding = findings[0]
        
        assert finding.id, "Finding should have id"
        assert finding.type, "Finding should have type"
        assert finding.text, "Finding should have text"
        assert finding.result, "Finding should have result"
        assert 0.0 <= finding.confidence <= 1.0, "Finding confidence should be in [0, 1]"
        assert finding.assignments is not None, "Finding should have assignments list"
