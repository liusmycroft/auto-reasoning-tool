"""
Property-based tests for AnswerAnalyzer.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the AnswerAnalyzer class.

**Validates: Requirements 4.1, 4.2**
"""

import uuid
from typing import List

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck

from src.core.answer_analyzer import AnswerAnalyzer, AnswerAnalyzerError
from src.core.models import (
    EnumOption,
    SourceLocation,
    Variable,
    VariableType,
)


# =============================================================================
# Strategies for generating test data
# =============================================================================

# Simple identifier strategy
identifier_strategy = st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,10}", fullmatch=True)


def make_source_location() -> SourceLocation:
    """Create a simple source location."""
    return SourceLocation(
        document_id="doc_1",
        section_index=0,
        line_number=0,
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
def number_variable_strategy(draw):
    """Generate a NUMBER type variable."""
    name = draw(identifier_strategy)
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.NUMBER,
        description=f"Number variable {name}",
        source_text=f"{name}: number",
        source_location=make_source_location(),
    )


@st.composite
def enum_variable_strategy(draw):
    """Generate an ENUM type variable."""
    name = draw(identifier_strategy)
    option_names = ["optionA", "optionB", "optionC"]
    options = [EnumOption(value=opt) for opt in option_names]
    
    return Variable(
        id=str(uuid.uuid4()),
        name=name,
        type=VariableType.ENUM,
        description=f"Enum variable {name}",
        enum_options=options,
        source_text=f"{name}: enum",
        source_location=make_source_location(),
    )


variable_strategy = st.one_of(
    bool_variable_strategy(),
    int_variable_strategy(),
    number_variable_strategy(),
    enum_variable_strategy(),
)


@st.composite
def variables_list_strategy(draw, min_size=1, max_size=3):
    """Generate a list of variables with unique names."""
    count = draw(st.integers(min_value=min_size, max_value=max_size))
    variables = []
    names_used = set()
    
    attempts = 0
    while len(variables) < count and attempts < count * 10:
        var = draw(variable_strategy)
        if var.name not in names_used:
            names_used.add(var.name)
            variables.append(var)
        attempts += 1
    
    return variables


# Simple answer text strategy
answer_strategy = st.text(
    alphabet=st.characters(whitelist_categories=('L', 'N', 'P', 'Z')),
    min_size=1,
    max_size=200,
).filter(lambda x: x.strip())


# =============================================================================
# Property Tests
# =============================================================================


class TestProperty10VariableAssignmentConfidence:
    """
    Property 10: 变量赋值置信度
    
    对于任意LLM回答分析结果，每个变量赋值应包含0.0到1.0之间的置信度分数。
    
    **Validates: Requirements 4.1, 4.2**
    """

    @given(
        variables=variables_list_strategy(min_size=1, max_size=3),
        answer=answer_strategy,
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_confidence_scores_in_valid_range(self, variables: List[Variable], answer: str):
        """
        For any analysis result, all variable assignments must have
        confidence scores between 0.0 and 1.0 (inclusive).
        
        Feature: smt-guardrails, Property 10: Variable assignment confidence scores
        must be in range [0.0, 1.0]
        """
        analyzer = AnswerAnalyzer()
        result = analyzer.analyze(answer, variables)
        
        # Every assignment must have confidence in [0.0, 1.0]
        for assignment in result.assignments:
            assert 0.0 <= assignment.confidence <= 1.0, (
                f"Confidence {assignment.confidence} for variable '{assignment.variable_name}' "
                f"is outside valid range [0.0, 1.0]"
            )

    @given(
        variables=variables_list_strategy(min_size=1, max_size=3),
        answer=answer_strategy,
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_overall_confidence_in_valid_range(self, variables: List[Variable], answer: str):
        """
        For any analysis result, the overall confidence must be
        between 0.0 and 1.0 (inclusive).
        
        Feature: smt-guardrails, Property 10: Overall confidence score
        must be in range [0.0, 1.0]
        """
        analyzer = AnswerAnalyzer()
        result = analyzer.analyze(answer, variables)
        
        assert 0.0 <= result.overall_confidence <= 1.0, (
            f"Overall confidence {result.overall_confidence} is outside valid range [0.0, 1.0]"
        )

    @given(bool_var=bool_variable_strategy())
    @settings(max_examples=100)
    def test_bool_variable_assignment_confidence(self, bool_var: Variable):
        """
        When a boolean value is matched, the assignment confidence
        must be in valid range [0.0, 1.0].
        
        Feature: smt-guardrails, Property 10: Boolean variable assignment confidence
        """
        analyzer = AnswerAnalyzer()
        
        # Test with explicit boolean values
        for answer in [
            f"{bool_var.name} is true",
            f"{bool_var.name} is false",
            f"{bool_var.name}是对的",
            f"{bool_var.name}是错的",
        ]:
            result = analyzer.analyze(answer, [bool_var])
            
            for assignment in result.assignments:
                assert 0.0 <= assignment.confidence <= 1.0, (
                    f"Boolean assignment confidence {assignment.confidence} "
                    f"is outside valid range [0.0, 1.0]"
                )

    @given(int_var=int_variable_strategy(), value=st.integers(min_value=-1000, max_value=1000))
    @settings(max_examples=100)
    def test_int_variable_assignment_confidence(self, int_var: Variable, value: int):
        """
        When an integer value is matched, the assignment confidence
        must be in valid range [0.0, 1.0].
        
        Feature: smt-guardrails, Property 10: Integer variable assignment confidence
        """
        analyzer = AnswerAnalyzer()
        
        answer = f"{int_var.name} is {value}"
        result = analyzer.analyze(answer, [int_var])
        
        for assignment in result.assignments:
            assert 0.0 <= assignment.confidence <= 1.0, (
                f"Integer assignment confidence {assignment.confidence} "
                f"is outside valid range [0.0, 1.0]"
            )

    @given(
        number_var=number_variable_strategy(),
        value=st.floats(min_value=-1000.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_number_variable_assignment_confidence(self, number_var: Variable, value: float):
        """
        When a numeric value is matched, the assignment confidence
        must be in valid range [0.0, 1.0].
        
        Feature: smt-guardrails, Property 10: Number variable assignment confidence
        """
        analyzer = AnswerAnalyzer()
        
        answer = f"{number_var.name} is {value}"
        result = analyzer.analyze(answer, [number_var])
        
        for assignment in result.assignments:
            assert 0.0 <= assignment.confidence <= 1.0, (
                f"Number assignment confidence {assignment.confidence} "
                f"is outside valid range [0.0, 1.0]"
            )

    @given(enum_var=enum_variable_strategy())
    @settings(max_examples=100)
    def test_enum_variable_assignment_confidence(self, enum_var: Variable):
        """
        When an enum value is matched, the assignment confidence
        must be in valid range [0.0, 1.0].
        
        Feature: smt-guardrails, Property 10: Enum variable assignment confidence
        """
        analyzer = AnswerAnalyzer()
        
        if enum_var.enum_options:
            for option in enum_var.enum_options:
                answer = f"{enum_var.name} is {option.value}"
                result = analyzer.analyze(answer, [enum_var])
                
                for assignment in result.assignments:
                    assert 0.0 <= assignment.confidence <= 1.0, (
                        f"Enum assignment confidence {assignment.confidence} "
                        f"is outside valid range [0.0, 1.0]"
                    )

    @given(variables=variables_list_strategy(min_size=1, max_size=3))
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_empty_answer_raises_error(self, variables: List[Variable]):
        """
        Empty answers should raise an AnswerAnalyzerError.
        
        Feature: smt-guardrails, Property 10: Empty answer handling
        **Validates: Requirement 4.3**
        """
        analyzer = AnswerAnalyzer()
        
        with pytest.raises(AnswerAnalyzerError):
            analyzer.analyze("", variables)
        
        with pytest.raises(AnswerAnalyzerError):
            analyzer.analyze("   ", variables)

    @given(answer=answer_strategy)
    @settings(max_examples=100)
    def test_no_variables_returns_zero_confidence(self, answer: str):
        """
        When no variables are provided, overall confidence should be 0.0.
        
        Feature: smt-guardrails, Property 10: No variables case
        """
        analyzer = AnswerAnalyzer()
        result = analyzer.analyze(answer, [])
        
        assert result.overall_confidence == 0.0, (
            f"Expected 0.0 confidence with no variables, got {result.overall_confidence}"
        )
        assert len(result.assignments) == 0, (
            f"Expected no assignments with no variables, got {len(result.assignments)}"
        )

    @given(
        variables=variables_list_strategy(min_size=1, max_size=3),
        answer=answer_strategy,
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_assignments_have_required_fields(self, variables: List[Variable], answer: str):
        """
        All variable assignments must have required fields populated.
        
        Feature: smt-guardrails, Property 10: Assignment completeness
        **Validates: Requirements 4.1, 4.2**
        """
        analyzer = AnswerAnalyzer()
        result = analyzer.analyze(answer, variables)
        
        for assignment in result.assignments:
            # Must have variable_id
            assert assignment.variable_id, "Assignment must have variable_id"
            # Must have variable_name
            assert assignment.variable_name, "Assignment must have variable_name"
            # Must have source_text
            assert assignment.source_text is not None, "Assignment must have source_text"
            # Must have explanation
            assert assignment.explanation, "Assignment must have explanation"
            # Confidence must be valid
            assert 0.0 <= assignment.confidence <= 1.0, (
                f"Confidence {assignment.confidence} is outside valid range"
            )

