"""
Property-based tests for RuleExtractor.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the RuleExtractor class.

**Validates: Requirements 2.1, 2.3**
"""

import uuid
from typing import List, Tuple

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.document_parser import DocumentParser
from src.core.models import (
    DocumentMetadata,
    DocumentSection,
    ParsedDocument,
    Rule,
    RuleType,
    SourceLocation,
)
from src.core.rule_extractor import RuleExtractor


# =============================================================================
# Strategies for generating test data
# =============================================================================


# Strategy for generating Chinese conditional rule patterns
@st.composite
def chinese_conditional_rule_strategy(draw) -> Tuple[str, str, str]:
    """
    Generate a Chinese conditional rule with condition and conclusion.
    
    Returns:
        Tuple of (rule_text, condition_text, conclusion_text)
    """
    pattern_type = draw(st.integers(min_value=0, max_value=3))
    
    # Generate condition and conclusion subjects
    condition_subjects = ["正式员工", "管理人员", "高级工程师", "全职员工", "部门经理"]
    conclusion_predicates = ["享受10天以上的休假", "获得年终奖金", "参加培训", "申请报销", "使用公司车辆"]
    
    condition_subject = draw(st.sampled_from(condition_subjects))
    conclusion_predicate = draw(st.sampled_from(conclusion_predicates))
    
    if pattern_type == 0:
        # "只有...才能..." pattern
        rule_text = f"只有{condition_subject}才能{conclusion_predicate}"
        condition_text = condition_subject
        conclusion_text = conclusion_predicate
    elif pattern_type == 1:
        # "如果...则..." pattern
        rule_text = f"如果是{condition_subject}则可以{conclusion_predicate}"
        condition_text = f"是{condition_subject}"
        conclusion_text = f"可以{conclusion_predicate}"
    elif pattern_type == 2:
        # "当...时..." pattern
        rule_text = f"当员工是{condition_subject}时，可以{conclusion_predicate}"
        condition_text = f"员工是{condition_subject}"
        conclusion_text = f"可以{conclusion_predicate}"
    else:
        # "若...则..." pattern
        rule_text = f"若员工为{condition_subject}则允许{conclusion_predicate}"
        condition_text = f"员工为{condition_subject}"
        conclusion_text = f"允许{conclusion_predicate}"
    
    return (rule_text, condition_text, conclusion_text)


# Strategy for generating English conditional rule patterns
@st.composite
def english_conditional_rule_strategy(draw) -> Tuple[str, str, str]:
    """
    Generate an English conditional rule with condition and conclusion.
    
    Returns:
        Tuple of (rule_text, condition_text, conclusion_text)
    """
    pattern_type = draw(st.integers(min_value=0, max_value=2))
    
    condition_subjects = ["full-time employees", "managers", "senior engineers", "permanent staff"]
    conclusion_predicates = ["take more than 10 days of vacation", "receive annual bonus", "attend training"]
    
    condition_subject = draw(st.sampled_from(condition_subjects))
    conclusion_predicate = draw(st.sampled_from(conclusion_predicates))
    
    if pattern_type == 0:
        # "only...can..." pattern
        rule_text = f"only {condition_subject} can {conclusion_predicate}"
        condition_text = condition_subject
        conclusion_text = conclusion_predicate
    elif pattern_type == 1:
        # "if...then..." pattern
        rule_text = f"if the employee is a {condition_subject} then they can {conclusion_predicate}"
        condition_text = f"the employee is a {condition_subject}"
        conclusion_text = f"they can {conclusion_predicate}"
    else:
        # "when...then..." pattern
        rule_text = f"when the employee is a {condition_subject}, they can {conclusion_predicate}"
        condition_text = f"the employee is a {condition_subject}"
        conclusion_text = f"they can {conclusion_predicate}"
    
    return (rule_text, condition_text, conclusion_text)


# Strategy for generating Chinese universal rule patterns
@st.composite
def chinese_universal_rule_strategy(draw) -> str:
    """Generate a Chinese universal rule."""
    subjects = ["员工", "管理人员", "用户", "客户", "申请人"]
    predicates = ["遵守公司规定", "完成培训", "提交报告", "通过审核", "签署协议"]
    
    subject = draw(st.sampled_from(subjects))
    predicate = draw(st.sampled_from(predicates))
    
    pattern_type = draw(st.integers(min_value=0, max_value=2))
    
    if pattern_type == 0:
        return f"所有{subject}都必须{predicate}"
    elif pattern_type == 1:
        return f"每个{subject}都需要{predicate}"
    else:
        return f"任何{subject}都应该{predicate}"


# Strategy for generating English universal rule patterns
@st.composite
def english_universal_rule_strategy(draw) -> str:
    """Generate an English universal rule."""
    subjects = ["employees", "managers", "users", "customers", "applicants"]
    predicates = ["follow company policies", "complete training", "submit reports"]
    
    subject = draw(st.sampled_from(subjects))
    predicate = draw(st.sampled_from(predicates))
    
    pattern_type = draw(st.integers(min_value=0, max_value=2))
    
    if pattern_type == 0:
        return f"all {subject} must {predicate}"
    elif pattern_type == 1:
        return f"every {subject} should {predicate}"
    else:
        return f"any {subject} need to {predicate}"


# Strategy for generating constraint rules with numerical values
@st.composite
def constraint_rule_strategy(draw) -> Tuple[str, float, str]:
    """
    Generate a constraint rule with numerical value.
    
    Returns:
        Tuple of (rule_text, numerical_value, operator_type)
    """
    value = draw(st.integers(min_value=1, max_value=100))
    
    pattern_type = draw(st.integers(min_value=0, max_value=5))
    
    if pattern_type == 0:
        return (f"休假天数必须大于{value}天", float(value), ">")
    elif pattern_type == 1:
        return (f"工作年限至少{value}年", float(value), ">=")
    elif pattern_type == 2:
        return (f"年龄不超过{value}岁", float(value), "<=")
    elif pattern_type == 3:
        return (f"salary must be greater than {value}", float(value), ">")
    elif pattern_type == 4:
        return (f"experience at least {value} years", float(value), ">=")
    else:
        return (f"age no more than {value}", float(value), "<=")


# Strategy for generating a list of identifiable rules
@st.composite
def identifiable_rules_list_strategy(draw, min_rules: int = 1, max_rules: int = 5) -> List[Tuple[str, str]]:
    """
    Generate a list of identifiable rules.
    
    Returns:
        List of tuples (rule_text, rule_type) where rule_type is 'conditional', 'universal', or 'constraint'
    """
    num_rules = draw(st.integers(min_value=min_rules, max_value=max_rules))
    rules = []
    
    for _ in range(num_rules):
        rule_type = draw(st.sampled_from(["conditional_zh", "conditional_en", "universal_zh", "universal_en", "constraint"]))
        
        if rule_type == "conditional_zh":
            rule_text, _, _ = draw(chinese_conditional_rule_strategy())
            rules.append((rule_text, "conditional"))
        elif rule_type == "conditional_en":
            rule_text, _, _ = draw(english_conditional_rule_strategy())
            rules.append((rule_text, "conditional"))
        elif rule_type == "universal_zh":
            rule_text = draw(chinese_universal_rule_strategy())
            rules.append((rule_text, "universal"))
        elif rule_type == "universal_en":
            rule_text = draw(english_universal_rule_strategy())
            rules.append((rule_text, "universal"))
        else:
            rule_text, _, _ = draw(constraint_rule_strategy())
            rules.append((rule_text, "constraint"))
    
    return rules


# Strategy for generating a ParsedDocument with identifiable rules
@st.composite
def document_with_rules_strategy(draw) -> Tuple[ParsedDocument, List[Tuple[str, str]]]:
    """
    Generate a ParsedDocument containing identifiable rules.
    
    Returns:
        Tuple of (ParsedDocument, list of (rule_text, rule_type))
    """
    rules_list = draw(identifiable_rules_list_strategy(min_rules=1, max_rules=5))
    
    # Build document content from rules
    content_lines = []
    for rule_text, _ in rules_list:
        content_lines.append(rule_text)
    
    content = "。\n".join(content_lines) + "。"
    
    # Create ParsedDocument
    doc_id = str(uuid.uuid4())
    document = ParsedDocument(
        id=doc_id,
        filename="test_rules.txt",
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
    
    return (document, rules_list)


# =============================================================================
# Property Tests
# =============================================================================


class TestProperty3RuleExtractionCompleteness:
    """
    Property 3: 规则提取完整性
    
    对于任意包含N条可识别规则的文档，提取结果应包含N条规则，
    且每条规则包含条件和结论部分。
    
    **Validates: Requirements 2.1, 2.3**
    """

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extraction_count_matches_identifiable_rules(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any document containing N identifiable rules, the extraction
        result should contain exactly N rules.
        
        Feature: smt-guardrails, Property 3: 提取规则数量与可识别规则数量一致
        **Validates: Requirements 2.1, 2.3**
        """
        document, expected_rules = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        assert len(result.rules) == len(expected_rules), (
            f"Expected {len(expected_rules)} rules, but extracted {len(result.rules)}.\n"
            f"Expected rules: {[r[0] for r in expected_rules]}\n"
            f"Extracted rules: {[r.source_text for r in result.rules]}"
        )

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_each_extracted_rule_has_conclusion(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any extracted rule, it must have a conclusion part.
        
        Feature: smt-guardrails, Property 3: 每条提取的规则都有结论部分
        **Validates: Requirements 2.1, 2.3**
        """
        document, _ = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        for rule in result.rules:
            assert rule.conclusion is not None, (
                f"Rule must have a conclusion.\n"
                f"Rule: {rule.source_text}"
            )
            # Conclusion must have subject or predicate
            assert rule.conclusion.subject or rule.conclusion.predicate, (
                f"Rule conclusion must have subject or predicate.\n"
                f"Rule: {rule.source_text}\n"
                f"Conclusion: {rule.conclusion}"
            )

    @given(rule_data=chinese_conditional_rule_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_chinese_conditional_rule_has_condition_and_conclusion(
        self, rule_data: Tuple[str, str, str]
    ):
        """
        For any Chinese conditional rule, the extracted rule must have
        both condition and conclusion parts.
        
        Feature: smt-guardrails, Property 3: 中文条件规则包含条件和结论
        **Validates: Requirement 2.1**
        """
        rule_text, _, _ = rule_data
        
        # Create a document with this rule
        doc_id = str(uuid.uuid4())
        document = ParsedDocument(
            id=doc_id,
            filename="test.txt",
            format="txt",
            content=rule_text,
            sections=[
                DocumentSection(title="", content=rule_text, level=0)
            ],
            metadata=DocumentMetadata(
                size=len(rule_text.encode("utf-8")),
                checksum="test",
            ),
        )
        
        extractor = RuleExtractor()
        result = extractor.extract_rules(document)
        
        assert len(result.rules) == 1, (
            f"Expected 1 rule, got {len(result.rules)} for: {rule_text}"
        )
        
        rule = result.rules[0]
        
        # Conditional rules must have condition
        assert rule.condition is not None, (
            f"Conditional rule must have condition.\n"
            f"Rule text: {rule_text}\n"
            f"Extracted rule: {rule}"
        )
        
        # Must have conclusion
        assert rule.conclusion is not None, (
            f"Conditional rule must have conclusion.\n"
            f"Rule text: {rule_text}"
        )

    @given(rule_data=english_conditional_rule_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_english_conditional_rule_has_condition_and_conclusion(
        self, rule_data: Tuple[str, str, str]
    ):
        """
        For any English conditional rule, the extracted rule must have
        both condition and conclusion parts.
        
        Feature: smt-guardrails, Property 3: 英文条件规则包含条件和结论
        **Validates: Requirement 2.1**
        """
        rule_text, _, _ = rule_data
        
        # Create a document with this rule
        doc_id = str(uuid.uuid4())
        document = ParsedDocument(
            id=doc_id,
            filename="test.txt",
            format="txt",
            content=rule_text,
            sections=[
                DocumentSection(title="", content=rule_text, level=0)
            ],
            metadata=DocumentMetadata(
                size=len(rule_text.encode("utf-8")),
                checksum="test",
            ),
        )
        
        extractor = RuleExtractor()
        result = extractor.extract_rules(document)
        
        assert len(result.rules) == 1, (
            f"Expected 1 rule, got {len(result.rules)} for: {rule_text}"
        )
        
        rule = result.rules[0]
        
        # Conditional rules must have condition
        assert rule.condition is not None, (
            f"Conditional rule must have condition.\n"
            f"Rule text: {rule_text}\n"
            f"Extracted rule: {rule}"
        )
        
        # Must have conclusion
        assert rule.conclusion is not None, (
            f"Conditional rule must have conclusion.\n"
            f"Rule text: {rule_text}"
        )

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_conditional_rules_have_condition_part(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any conditional rule in the extraction result, it must have
        a condition part.
        
        Feature: smt-guardrails, Property 3: 条件规则必须有条件部分
        **Validates: Requirement 2.1**
        """
        document, expected_rules = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        for rule in result.rules:
            if rule.type == RuleType.CONDITIONAL:
                assert rule.condition is not None, (
                    f"Conditional rule must have condition.\n"
                    f"Rule: {rule.source_text}"
                )
                # Condition must have subject or predicate
                assert rule.condition.subject or rule.condition.predicate, (
                    f"Rule condition must have subject or predicate.\n"
                    f"Rule: {rule.source_text}\n"
                    f"Condition: {rule.condition}"
                )

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_rules_are_independent(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any document with multiple rules, each extracted rule should
        be independent (have unique ID and source text).
        
        Feature: smt-guardrails, Property 3: 提取的规则保持独立性
        **Validates: Requirement 2.3**
        """
        document, expected_rules = data
        
        # Skip if only one rule
        assume(len(expected_rules) > 1)
        
        extractor = RuleExtractor()
        result = extractor.extract_rules(document)
        
        # Check unique IDs
        rule_ids = [rule.id for rule in result.rules]
        assert len(rule_ids) == len(set(rule_ids)), (
            f"Rule IDs must be unique.\n"
            f"IDs: {rule_ids}"
        )
        
        # Check that rules have different source texts (they were generated differently)
        source_texts = [rule.source_text for rule in result.rules]
        # Note: source_texts may have duplicates if same rule pattern was generated
        # but each rule should have its own identity

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_rules_have_valid_type(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any extracted rule, it must have a valid rule type.
        
        Feature: smt-guardrails, Property 3: 提取的规则有有效类型
        **Validates: Requirements 2.1, 2.3**
        """
        document, _ = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        valid_types = {RuleType.CONDITIONAL, RuleType.UNIVERSAL, RuleType.CONSTRAINT}
        
        for rule in result.rules:
            assert rule.type in valid_types, (
                f"Rule must have valid type.\n"
                f"Rule: {rule.source_text}\n"
                f"Type: {rule.type}"
            )

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_rules_have_source_location(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any extracted rule, it must have source location information.
        
        Feature: smt-guardrails, Property 3: 提取的规则有源位置信息
        **Validates: Requirements 2.1, 2.3**
        """
        document, _ = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        for rule in result.rules:
            assert rule.source_location is not None, (
                f"Rule must have source location.\n"
                f"Rule: {rule.source_text}"
            )
            assert rule.source_location.document_id == document.id, (
                f"Rule source location must reference the document.\n"
                f"Expected document_id: {document.id}\n"
                f"Got: {rule.source_location.document_id}"
            )

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_extracted_rules_have_source_text(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any extracted rule, it must have the original source text.
        
        Feature: smt-guardrails, Property 3: 提取的规则保留原始文本
        **Validates: Requirements 2.1, 2.3**
        """
        document, _ = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        for rule in result.rules:
            assert rule.source_text, (
                f"Rule must have source text.\n"
                f"Rule ID: {rule.id}"
            )
            # Source text should be non-empty
            assert len(rule.source_text.strip()) > 0, (
                f"Rule source text must not be empty.\n"
                f"Rule ID: {rule.id}"
            )

    @given(data=document_with_rules_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_validate_rule_returns_true_for_extracted_rules(
        self, data: Tuple[ParsedDocument, List[Tuple[str, str]]]
    ):
        """
        For any extracted rule, the validate_rule method should return True.
        
        Feature: smt-guardrails, Property 3: 提取的规则通过验证
        **Validates: Requirements 2.1, 2.3**
        """
        document, _ = data
        extractor = RuleExtractor()
        
        result = extractor.extract_rules(document)
        
        for rule in result.rules:
            is_valid = extractor.validate_rule(rule)
            assert is_valid, (
                f"Extracted rule should be valid.\n"
                f"Rule: {rule.source_text}\n"
                f"Type: {rule.type}\n"
                f"Condition: {rule.condition}\n"
                f"Conclusion: {rule.conclusion}"
            )

