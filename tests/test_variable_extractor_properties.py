"""
Property-based tests for VariableExtractor.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the VariableExtractor class.

**Validates: Requirement 2.2**
"""

import uuid
from typing import List, Tuple

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.models import (
    DocumentMetadata,
    DocumentSection,
    ParsedDocument,
    Variable,
    VariableType,
)
from src.core.variable_extractor import VariableExtractor


# =============================================================================
# Strategies for generating test data
# =============================================================================


# Strategy for generating Chinese variable definitions
@st.composite
def chinese_variable_strategy(draw) -> Tuple[str, str, VariableType]:
    """
    Generate a Chinese variable definition.
    
    The VariableExtractor supports explicit type format: "类型为XXX" or "类型是XXX"
    and also infers type from description keywords.
    
    Returns:
        Tuple of (variable_text, variable_name, expected_type)
    """
    var_names = ["employee_type", "vacation_days", "is_manager", "salary_level", "department"]
    var_name = draw(st.sampled_from(var_names))
    
    var_type = draw(st.sampled_from(list(VariableType)))
    
    if var_type == VariableType.BOOL:
        # Use explicit type format or keywords that trigger type inference
        descriptions = [
            "是否为正式员工，类型为BOOL",
            "是否为管理人员，类型是布尔",
            "是否已通过审核，true或false",  # Inferred from "true" "false"
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    elif var_type == VariableType.INT:
        descriptions = [
            "工作年限，类型为INT",
            "休假天数，类型是整数",
            "员工数量，类型为INT",
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    elif var_type == VariableType.NUMBER:
        descriptions = [
            "工资金额，类型为NUMBER",
            "绩效分数，类型是数值",
            "报销比例，类型为NUMBER",
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    else:  # ENUM
        descriptions = [
            "员工类型，枚举值包括：正式员工、临时员工、实习生",
            "部门名称，选项：技术部、市场部、人事部",
            "职级，可选值：初级、中级、高级",
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    
    return (var_text, var_name, var_type)


# Strategy for generating English variable definitions
@st.composite
def english_variable_strategy(draw) -> Tuple[str, str, VariableType]:
    """
    Generate an English variable definition.
    
    The VariableExtractor supports explicit type format: "type is XXX"
    and also infers type from description keywords.
    
    Returns:
        Tuple of (variable_text, variable_name, expected_type)
    """
    var_names = ["employee_status", "years_of_service", "is_active", "pay_grade", "team_name"]
    var_name = draw(st.sampled_from(var_names))
    
    var_type = draw(st.sampled_from(list(VariableType)))
    
    if var_type == VariableType.BOOL:
        descriptions = [
            "whether the employee is full-time, type is BOOL",
            "is manager status, type is BOOL",
            "has passed review, yes or no",  # Inferred from "yes" "no"
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    elif var_type == VariableType.INT:
        descriptions = [
            "years of experience, type is INT",
            "number of vacation days, type is INT",
            "employee count, type is INT",
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    elif var_type == VariableType.NUMBER:
        descriptions = [
            "salary amount, type is NUMBER",
            "performance score, type is NUMBER",
            "reimbursement ratio, type is NUMBER",
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    else:  # ENUM
        descriptions = [
            "employee type, options: full-time, part-time, intern",
            "department name, choices include: engineering, marketing, hr",
            "job level, can be junior, mid, senior",
        ]
        desc = draw(st.sampled_from(descriptions))
        var_text = f"{var_name}: {desc}"
    
    return (var_text, var_name, var_type)


# Strategy for generating ENUM variable definitions with options
@st.composite
def enum_variable_strategy(draw) -> Tuple[str, str, List[str]]:
    """
    Generate an ENUM variable definition with options.
    
    Returns:
        Tuple of (variable_text, variable_name, expected_options)
    """
    var_names = ["status", "category", "level", "role", "priority"]
    var_name = draw(st.sampled_from(var_names))
    
    # Generate 2-5 unique options
    num_options = draw(st.integers(min_value=2, max_value=5))
    
    # Chinese options
    chinese_options_pool = ["正式员工", "临时员工", "实习生", "顾问", "外包"]
    english_options_pool = ["active", "inactive", "pending", "approved", "rejected"]
    
    is_chinese = draw(st.booleans())
    
    if is_chinese:
        options = draw(st.lists(
            st.sampled_from(chinese_options_pool),
            min_size=num_options,
            max_size=num_options,
            unique=True,
        ))
        options_str = "、".join(options)
        var_text = f"{var_name}: 状态类型，枚举值包括：{options_str}"
    else:
        options = draw(st.lists(
            st.sampled_from(english_options_pool),
            min_size=num_options,
            max_size=num_options,
            unique=True,
        ))
        options_str = ", ".join(options)
        var_text = f"{var_name}: status type, options: {options_str}"
    
    return (var_text, var_name, options)


# Strategy for generating a list of variable definitions
@st.composite
def variable_list_strategy(draw, min_vars: int = 1, max_vars: int = 5) -> List[Tuple[str, str, VariableType]]:
    """
    Generate a list of variable definitions.
    
    Returns:
        List of tuples (variable_text, variable_name, expected_type)
    """
    num_vars = draw(st.integers(min_value=min_vars, max_value=max_vars))
    variables = []
    used_names = set()
    
    for _ in range(num_vars):
        is_chinese = draw(st.booleans())
        
        if is_chinese:
            var_text, var_name, var_type = draw(chinese_variable_strategy())
        else:
            var_text, var_name, var_type = draw(english_variable_strategy())
        
        # Ensure unique names by appending index if needed
        original_name = var_name
        counter = 1
        while var_name in used_names:
            var_name = f"{original_name}_{counter}"
            var_text = var_text.replace(original_name, var_name, 1)
            counter += 1
        
        used_names.add(var_name)
        variables.append((var_text, var_name, var_type))
    
    return variables


# Strategy for generating a ParsedDocument with variable definitions
@st.composite
def document_with_variables_strategy(draw) -> Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]:
    """
    Generate a ParsedDocument containing variable definitions.
    
    Returns:
        Tuple of (ParsedDocument, list of (variable_text, variable_name, expected_type))
    """
    variables_list = draw(variable_list_strategy(min_vars=1, max_vars=5))
    
    # Build document content from variables
    content_lines = []
    for var_text, _, _ in variables_list:
        content_lines.append(var_text)
    
    content = "\n".join(content_lines)
    
    # Create ParsedDocument
    doc_id = str(uuid.uuid4())
    document = ParsedDocument(
        id=doc_id,
        filename="test_variables.txt",
        format="txt",
        content=content,
        sections=[
            DocumentSection(
                title="",
                content=content,
                level=0,
            )
        ],
        metadata=DocumentMetadata(
            size=len(content.encode("utf-8")),
            checksum="test_checksum",
        ),
    )
    
    return (document, variables_list)


def create_document_from_text(text: str) -> ParsedDocument:
    """Helper to create a ParsedDocument from text."""
    doc_id = str(uuid.uuid4())
    return ParsedDocument(
        id=doc_id,
        filename="test.txt",
        format="txt",
        content=text,
        sections=[
            DocumentSection(title="", content=text, level=0)
        ],
        metadata=DocumentMetadata(
            size=len(text.encode("utf-8")),
            checksum="test",
        ),
    )


# =============================================================================
# Property Tests - Property 5: 变量提取完整性
# =============================================================================


class TestProperty5VariableExtractionCompleteness:
    """
    Property 5: 变量提取完整性
    
    对于任意包含变量定义的文档，提取结果应包含所有变量，
    且每个变量包含名称、类型和描述。
    
    **Validates: Requirement 2.2**
    """

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extraction_count_matches_variable_definitions(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any document containing N variable definitions, the extraction
        result should contain exactly N variables.
        
        Feature: smt-guardrails, Property 5: 提取变量数量与定义数量一致
        **Validates: Requirement 2.2**
        """
        document, expected_vars = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        assert len(result.variables) == len(expected_vars), (
            f"Expected {len(expected_vars)} variables, but extracted {len(result.variables)}.\n"
            f"Expected variables: {[v[1] for v in expected_vars]}\n"
            f"Extracted variables: {[v.name for v in result.variables]}"
        )


    @given(var_data=chinese_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_chinese_variable_has_name_type_description(
        self, var_data: Tuple[str, str, VariableType]
    ):
        """
        For any Chinese variable definition, the extracted variable must have
        name, type, and description.
        
        Feature: smt-guardrails, Property 5: 中文变量包含名称、类型和描述
        **Validates: Requirement 2.2**
        """
        var_text, expected_name, _ = var_data
        
        document = create_document_from_text(var_text)
        extractor = VariableExtractor()
        result = extractor.extract_variables(document)
        
        assert len(result.variables) == 1, (
            f"Expected 1 variable, got {len(result.variables)} for: {var_text}"
        )
        
        variable = result.variables[0]
        
        # Must have name
        assert variable.name, (
            f"Variable must have name.\n"
            f"Variable text: {var_text}"
        )
        assert variable.name == expected_name, (
            f"Variable name mismatch.\n"
            f"Expected: {expected_name}\n"
            f"Got: {variable.name}"
        )
        
        # Must have type
        assert variable.type is not None, (
            f"Variable must have type.\n"
            f"Variable text: {var_text}"
        )
        
        # Must have description
        assert variable.description, (
            f"Variable must have description.\n"
            f"Variable text: {var_text}"
        )

    @given(var_data=english_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_english_variable_has_name_type_description(
        self, var_data: Tuple[str, str, VariableType]
    ):
        """
        For any English variable definition, the extracted variable must have
        name, type, and description.
        
        Feature: smt-guardrails, Property 5: 英文变量包含名称、类型和描述
        **Validates: Requirement 2.2**
        """
        var_text, expected_name, _ = var_data
        
        document = create_document_from_text(var_text)
        extractor = VariableExtractor()
        result = extractor.extract_variables(document)
        
        assert len(result.variables) == 1, (
            f"Expected 1 variable, got {len(result.variables)} for: {var_text}"
        )
        
        variable = result.variables[0]
        
        # Must have name
        assert variable.name, (
            f"Variable must have name.\n"
            f"Variable text: {var_text}"
        )
        assert variable.name == expected_name, (
            f"Variable name mismatch.\n"
            f"Expected: {expected_name}\n"
            f"Got: {variable.name}"
        )
        
        # Must have type
        assert variable.type is not None, (
            f"Variable must have type.\n"
            f"Variable text: {var_text}"
        )
        
        # Must have description
        assert variable.description, (
            f"Variable must have description.\n"
            f"Variable text: {var_text}"
        )


    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_each_extracted_variable_has_required_fields(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted variable, it must have name, type, and description.
        
        Feature: smt-guardrails, Property 5: 每个提取的变量都有必需字段
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            # Must have name
            assert variable.name, (
                f"Variable must have name.\n"
                f"Source text: {variable.source_text}"
            )
            
            # Must have type
            assert variable.type is not None, (
                f"Variable must have type.\n"
                f"Variable: {variable.name}\n"
                f"Source text: {variable.source_text}"
            )
            
            # Must have description
            assert variable.description, (
                f"Variable must have description.\n"
                f"Variable: {variable.name}\n"
                f"Source text: {variable.source_text}"
            )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_variables_have_source_location(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted variable, it must have source location information.
        
        Feature: smt-guardrails, Property 5: 提取的变量有源位置信息
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            assert variable.source_location is not None, (
                f"Variable must have source location.\n"
                f"Variable: {variable.name}"
            )
            assert variable.source_location.document_id == document.id, (
                f"Variable source location must reference the document.\n"
                f"Expected document_id: {document.id}\n"
                f"Got: {variable.source_location.document_id}"
            )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_variables_have_source_text(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted variable, it must have the original source text.
        
        Feature: smt-guardrails, Property 5: 提取的变量保留原始文本
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            assert variable.source_text, (
                f"Variable must have source text.\n"
                f"Variable: {variable.name}"
            )
            # Source text should be non-empty
            assert len(variable.source_text.strip()) > 0, (
                f"Variable source text must not be empty.\n"
                f"Variable: {variable.name}"
            )


    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_variables_are_independent(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any document with multiple variables, each extracted variable should
        be independent (have unique ID).
        
        Feature: smt-guardrails, Property 5: 提取的变量保持独立性
        **Validates: Requirement 2.2**
        """
        document, expected_vars = data
        
        # Skip if only one variable
        assume(len(expected_vars) > 1)
        
        extractor = VariableExtractor()
        result = extractor.extract_variables(document)
        
        # Check unique IDs
        var_ids = [var.id for var in result.variables]
        assert len(var_ids) == len(set(var_ids)), (
            f"Variable IDs must be unique.\n"
            f"IDs: {var_ids}"
        )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_validate_variable_returns_true_for_extracted_variables(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted variable, the validate_variable method should return True.
        
        Feature: smt-guardrails, Property 5: 提取的变量通过验证
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            is_valid = extractor.validate_variable(variable)
            assert is_valid, (
                f"Extracted variable should be valid.\n"
                f"Variable: {variable.name}\n"
                f"Type: {variable.type}\n"
                f"Description: {variable.description}\n"
                f"Enum options: {variable.enum_options}"
            )


# =============================================================================
# Property Tests - Property 6: 变量类型正确性
# =============================================================================


class TestProperty6VariableTypeCorrectness:
    """
    Property 6: 变量类型正确性
    
    对于任意变量定义，变量类型应为BOOL、INT、NUMBER或ENUM之一，
    且枚举类型应包含有效的选项列表。
    
    **Validates: Requirement 2.2**
    """

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_variable_type_is_valid(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted variable, the type must be one of BOOL, INT, NUMBER, or ENUM.
        
        Feature: smt-guardrails, Property 6: 变量类型为有效类型之一
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        valid_types = {VariableType.BOOL, VariableType.INT, VariableType.NUMBER, VariableType.ENUM}
        
        for variable in result.variables:
            assert variable.type in valid_types, (
                f"Variable type must be one of BOOL, INT, NUMBER, or ENUM.\n"
                f"Variable: {variable.name}\n"
                f"Type: {variable.type}\n"
                f"Source text: {variable.source_text}"
            )


    @given(enum_data=enum_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_enum_variable_has_valid_options(
        self, enum_data: Tuple[str, str, List[str]]
    ):
        """
        For any ENUM variable definition, the extracted variable must have
        a valid list of options.
        
        Feature: smt-guardrails, Property 6: 枚举变量包含有效选项列表
        **Validates: Requirement 2.2**
        """
        var_text, expected_name, expected_options = enum_data
        
        document = create_document_from_text(var_text)
        extractor = VariableExtractor()
        result = extractor.extract_variables(document)
        
        assert len(result.variables) == 1, (
            f"Expected 1 variable, got {len(result.variables)} for: {var_text}"
        )
        
        variable = result.variables[0]
        
        # Must be ENUM type
        assert variable.type == VariableType.ENUM, (
            f"Variable with options should be ENUM type.\n"
            f"Variable text: {var_text}\n"
            f"Got type: {variable.type}"
        )
        
        # Must have enum_options
        assert variable.enum_options is not None, (
            f"ENUM variable must have enum_options.\n"
            f"Variable: {variable.name}\n"
            f"Source text: {var_text}"
        )
        
        # Must have at least one option
        assert len(variable.enum_options) > 0, (
            f"ENUM variable must have at least one option.\n"
            f"Variable: {variable.name}\n"
            f"Source text: {var_text}"
        )
        
        # Each option must have a value
        for option in variable.enum_options:
            assert option.value, (
                f"Each enum option must have a value.\n"
                f"Variable: {variable.name}\n"
                f"Option: {option}"
            )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_enum_variables_have_options(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted ENUM variable, it must have a non-empty list of options.
        
        Feature: smt-guardrails, Property 6: 所有枚举变量都有选项
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            if variable.type == VariableType.ENUM:
                # Must have enum_options
                assert variable.enum_options is not None, (
                    f"ENUM variable must have enum_options.\n"
                    f"Variable: {variable.name}\n"
                    f"Source text: {variable.source_text}"
                )
                
                # Must have at least one option
                assert len(variable.enum_options) > 0, (
                    f"ENUM variable must have at least one option.\n"
                    f"Variable: {variable.name}\n"
                    f"Source text: {variable.source_text}"
                )


    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_enum_options_have_unique_values(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any ENUM variable, the options must have unique values.
        
        Feature: smt-guardrails, Property 6: 枚举选项值唯一
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            if variable.type == VariableType.ENUM and variable.enum_options:
                values = [opt.value for opt in variable.enum_options]
                assert len(values) == len(set(values)), (
                    f"ENUM options must have unique values.\n"
                    f"Variable: {variable.name}\n"
                    f"Values: {values}"
                )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_validate_enum_options_returns_true_for_enum_variables(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted ENUM variable, the validate_enum_options method
        should return True.
        
        Feature: smt-guardrails, Property 6: 枚举变量通过选项验证
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            if variable.type == VariableType.ENUM:
                is_valid = extractor.validate_enum_options(variable)
                assert is_valid, (
                    f"ENUM variable should pass enum options validation.\n"
                    f"Variable: {variable.name}\n"
                    f"Options: {variable.enum_options}"
                )

    @given(var_data=chinese_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_chinese_variable_type_matches_definition(
        self, var_data: Tuple[str, str, VariableType]
    ):
        """
        For any Chinese variable definition with explicit type, the extracted
        type should match the definition.
        
        Feature: smt-guardrails, Property 6: 中文变量类型与定义匹配
        **Validates: Requirement 2.2**
        """
        var_text, _, expected_type = var_data
        
        document = create_document_from_text(var_text)
        extractor = VariableExtractor()
        result = extractor.extract_variables(document)
        
        assert len(result.variables) == 1, (
            f"Expected 1 variable, got {len(result.variables)} for: {var_text}"
        )
        
        variable = result.variables[0]
        
        # Type should match expected type
        assert variable.type == expected_type, (
            f"Variable type should match definition.\n"
            f"Variable text: {var_text}\n"
            f"Expected type: {expected_type}\n"
            f"Got type: {variable.type}"
        )


    @given(var_data=english_variable_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_english_variable_type_matches_definition(
        self, var_data: Tuple[str, str, VariableType]
    ):
        """
        For any English variable definition with explicit type, the extracted
        type should match the definition.
        
        Feature: smt-guardrails, Property 6: 英文变量类型与定义匹配
        **Validates: Requirement 2.2**
        """
        var_text, _, expected_type = var_data
        
        document = create_document_from_text(var_text)
        extractor = VariableExtractor()
        result = extractor.extract_variables(document)
        
        assert len(result.variables) == 1, (
            f"Expected 1 variable, got {len(result.variables)} for: {var_text}"
        )
        
        variable = result.variables[0]
        
        # Type should match expected type
        assert variable.type == expected_type, (
            f"Variable type should match definition.\n"
            f"Variable text: {var_text}\n"
            f"Expected type: {expected_type}\n"
            f"Got type: {variable.type}"
        )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_non_enum_variables_do_not_require_options(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any non-ENUM variable, enum_options can be None or empty.
        
        Feature: smt-guardrails, Property 6: 非枚举变量不需要选项
        **Validates: Requirement 2.2**
        """
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        for variable in result.variables:
            if variable.type != VariableType.ENUM:
                # validate_enum_options should return True for non-ENUM types
                is_valid = extractor.validate_enum_options(variable)
                assert is_valid, (
                    f"Non-ENUM variable should pass enum options validation.\n"
                    f"Variable: {variable.name}\n"
                    f"Type: {variable.type}"
                )

    @given(data=document_with_variables_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_variable_name_is_valid_identifier(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str, VariableType]]]
    ):
        """
        For any extracted variable, the name must be a valid identifier
        (starts with letter or underscore, contains only alphanumeric and underscore).
        
        Feature: smt-guardrails, Property 6: 变量名是有效标识符
        **Validates: Requirement 2.2**
        """
        import re
        
        document, _ = data
        extractor = VariableExtractor()
        
        result = extractor.extract_variables(document)
        
        identifier_pattern = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
        
        for variable in result.variables:
            assert identifier_pattern.match(variable.name), (
                f"Variable name must be a valid identifier.\n"
                f"Variable name: {variable.name}\n"
                f"Source text: {variable.source_text}"
            )
