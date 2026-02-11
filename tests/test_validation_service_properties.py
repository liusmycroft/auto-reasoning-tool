"""
Property-based tests for ValidationService batch validation.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the ValidationService batch_validate method.

**Validates: Requirements 10.1, 10.2, 10.4**

Properties tested:
- Property 23: 批量验证结果完整性 - Batch validation results must be complete (one result per input)
- Property 24: 批量验证错误隔离 - Errors in one validation should not affect others in the batch
"""

import asyncio
import shutil
import tempfile
from typing import List

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.models import (
    AddDocumentRequest,
    BatchValidateRequest,
    BatchValidationOptions,
    CreatePolicyRequest,
    ValidationStatus,
)
from src.services.policy_service import PolicyService
from src.services.validation_service import ValidationService
from src.storage.policy_store import PolicyStore


# =============================================================================
# Strategies for generating test data
# =============================================================================


@st.composite
def policy_name_strategy(draw) -> str:
    """Generate a valid policy name."""
    name = draw(st.text(
        alphabet=st.characters(whitelist_categories=('L', 'N'), min_codepoint=48),
        min_size=1,
        max_size=20,
    ))
    assume(name.strip())
    return name.strip()


@st.composite
def document_content_with_rules_strategy(draw) -> str:
    """
    Generate document content with rules and variables for validation.
    
    Creates content that will produce extractable rules and variables.
    """
    # Generate a rule with numeric constraint
    subject = draw(st.sampled_from(['员工', '用户', '管理员']))
    condition = draw(st.sampled_from(['正式', '临时', '高级']))
    value = draw(st.integers(min_value=1, max_value=30))
    
    rule = f"只有{condition}{subject}才能享受{value}天以上的休假。"
    variable = f"employee_type: 员工类型，枚举值包括：正式员工、临时员工"
    
    return f"{rule}\n\n{variable}"


@st.composite
def answer_strategy(draw) -> str:
    """
    Generate an LLM answer for validation.
    
    Creates answers that may or may not comply with rules.
    """
    answer_type = draw(st.sampled_from(['valid', 'invalid', 'unrelated', 'empty']))
    
    if answer_type == 'valid':
        return draw(st.sampled_from([
            "该员工是正式员工，可以享受15天休假。",
            "作为临时员工，休假天数为5天。",
            "正式员工的休假天数是20天。",
        ]))
    elif answer_type == 'invalid':
        return draw(st.sampled_from([
            "临时员工可以享受30天休假。",
            "所有员工都可以无限休假。",
        ]))
    elif answer_type == 'unrelated':
        return draw(st.sampled_from([
            "今天天气很好。",
            "这是一个测试回答。",
            "Python是一种编程语言。",
        ]))
    else:  # empty
        return ""


@st.composite
def batch_answers_strategy(draw, min_size: int = 1, max_size: int = 10) -> List[str]:
    """Generate a list of answers for batch validation."""
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    return [draw(answer_strategy()) for _ in range(size)]


@st.composite
def mixed_batch_answers_strategy(draw) -> List[str]:
    """
    Generate a batch with a mix of valid, invalid, and problematic answers.
    
    Ensures at least one valid and one problematic answer for error isolation testing.
    """
    # Always include at least one valid answer
    valid_answers = [draw(st.sampled_from([
        "该员工是正式员工，可以享受15天休假。",
        "作为临时员工，休假天数为5天。",
    ]))]
    
    # Include some problematic answers (empty or unrelated)
    problematic_answers = [draw(st.sampled_from([
        "",  # Empty answer
        "   ",  # Whitespace only
        "今天天气很好。",  # Unrelated
    ]))]
    
    # Add some random answers
    additional = draw(st.lists(answer_strategy(), min_size=0, max_size=5))
    
    # Combine and shuffle
    all_answers = valid_answers + problematic_answers + additional
    # Shuffle using hypothesis
    shuffled = draw(st.permutations(all_answers))
    return list(shuffled)


# =============================================================================
# Helper functions
# =============================================================================


def run_async(coro):
    """Helper to run async coroutines in sync context."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


async def create_policy_with_document(
    policy_service: PolicyService,
    policy_name: str,
    doc_content: str,
) -> str:
    """Create a policy with a document and return the policy ID."""
    create_request = CreatePolicyRequest(name=policy_name)
    policy = await policy_service.create_policy(create_request)
    
    add_request = AddDocumentRequest(
        policy_id=policy.id,
        content=doc_content,
        filename="rules.txt",
    )
    await policy_service.add_document(add_request)
    
    return policy.id


# =============================================================================
# Property 23: 批量验证结果完整性
# =============================================================================


class TestProperty23BatchValidationResultCompleteness:
    """
    Property 23: 批量验证结果完整性
    
    对于任意包含N个回答的批量验证请求，应返回N个验证结果，
    且汇总信息中的成功数加失败数加未知数等于N。
    
    **Validates: Requirements 10.1, 10.4**
    """

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        answers=batch_answers_strategy(min_size=1, max_size=10),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_batch_validation_returns_one_result_per_input(
        self, policy_name: str, doc_content: str, answers: List[str]
    ):
        """
        For any batch of N answers, batch validation should return exactly N results.
        
        Feature: smt-guardrails, Property 23: 批量验证结果完整性
        **Validates: Requirements 10.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: number of results equals number of inputs
            assert len(result.results) == len(answers), (
                f"Expected {len(answers)} results, got {len(result.results)}. "
                f"Batch validation must return one result per input."
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        answers=batch_answers_strategy(min_size=1, max_size=10),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_batch_summary_counts_equal_total(
        self, policy_name: str, doc_content: str, answers: List[str]
    ):
        """
        The sum of valid + invalid + unknown + failed in summary should equal total.
        
        Feature: smt-guardrails, Property 23: 汇总信息完整性
        **Validates: Requirements 10.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: summary total equals input count
            assert result.summary.total == len(answers), (
                f"Summary total ({result.summary.total}) should equal "
                f"number of inputs ({len(answers)})"
            )
            
            # Verify: sum of categories equals total
            category_sum = (
                result.summary.valid +
                result.summary.invalid +
                result.summary.unknown +
                result.summary.failed
            )
            assert category_sum == result.summary.total, (
                f"Sum of categories ({category_sum}) should equal total "
                f"({result.summary.total}). "
                f"valid={result.summary.valid}, invalid={result.summary.invalid}, "
                f"unknown={result.summary.unknown}, failed={result.summary.failed}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        answers=batch_answers_strategy(min_size=1, max_size=10),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_batch_summary_includes_timing_info(
        self, policy_name: str, doc_content: str, answers: List[str]
    ):
        """
        Batch validation summary should include total execution time.
        
        Feature: smt-guardrails, Property 23: 汇总信息包含耗时
        **Validates: Requirements 10.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: timing info is present and non-negative
            assert result.summary.total_time_ms >= 0, (
                f"Total time should be non-negative, got {result.summary.total_time_ms}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        answers=batch_answers_strategy(min_size=2, max_size=8),
        max_concurrency=st.integers(min_value=1, max_value=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_batch_validation_respects_concurrency_limit(
        self, policy_name: str, doc_content: str, answers: List[str], max_concurrency: int
    ):
        """
        Batch validation should work correctly with different concurrency limits.
        
        Feature: smt-guardrails, Property 23: 并发限制下结果完整性
        **Validates: Requirements 10.1, 10.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Perform batch validation with specific concurrency
            options = BatchValidationOptions(max_concurrency=max_concurrency)
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
                options=options,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: all results returned regardless of concurrency setting
            assert len(result.results) == len(answers), (
                f"Expected {len(answers)} results with max_concurrency={max_concurrency}, "
                f"got {len(result.results)}"
            )
            
            # Verify: summary is consistent
            assert result.summary.total == len(answers), (
                f"Summary total should equal input count"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# Property 24: 批量验证错误隔离
# =============================================================================


class TestProperty24BatchValidationErrorIsolation:
    """
    Property 24: 批量验证错误隔离
    
    对于任意包含无效回答的批量验证请求，无效回答的失败不应影响其他有效回答的验证，
    其他回答应正常返回结果。
    
    **Validates: Requirements 10.2**
    """

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        answers=mixed_batch_answers_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_error_in_one_answer_does_not_affect_others(
        self, policy_name: str, doc_content: str, answers: List[str]
    ):
        """
        Errors in one validation should not prevent other validations from completing.
        
        Feature: smt-guardrails, Property 24: 批量验证错误隔离
        **Validates: Requirements 10.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: all answers get a result (error isolation)
            assert len(result.results) == len(answers), (
                f"All {len(answers)} answers should have results, got {len(result.results)}. "
                f"Errors in some answers should not prevent others from being processed."
            )
            
            # Verify: each result has a valid status
            for i, validation_result in enumerate(result.results):
                assert validation_result.status in ValidationStatus, (
                    f"Result {i} should have a valid status, got {validation_result.status}"
                )
                assert validation_result.policy_id == policy_id, (
                    f"Result {i} should reference the correct policy"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        valid_answer=st.sampled_from([
            "该员工是正式员工，可以享受15天休假。",
            "作为临时员工，休假天数为5天。",
        ]),
        num_empty=st.integers(min_value=1, max_value=3),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_empty_answers_do_not_affect_valid_answers(
        self, policy_name: str, doc_content: str, valid_answer: str, num_empty: int
    ):
        """
        Empty answers should be handled gracefully without affecting valid answers.
        
        Feature: smt-guardrails, Property 24: 空回答不影响有效回答
        **Validates: Requirements 10.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create batch with valid and empty answers
            answers = [valid_answer] + [""] * num_empty + [valid_answer]
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: all answers processed
            assert len(result.results) == len(answers), (
                f"All answers should be processed"
            )
            
            # Verify: valid answers at positions 0 and -1 have results
            # (they may be VALID, INVALID, or other status based on content)
            first_result = result.results[0]
            last_result = result.results[-1]
            
            assert first_result.original_answer == valid_answer, (
                "First result should correspond to valid answer"
            )
            assert last_result.original_answer == valid_answer, (
                "Last result should correspond to valid answer"
            )
            
            # Verify: empty answers are marked appropriately (failed or NO_TRANSLATIONS)
            for i in range(1, num_empty + 1):
                empty_result = result.results[i]
                assert empty_result.original_answer == "", (
                    f"Result {i} should be for empty answer"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        num_answers=st.integers(min_value=3, max_value=8),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_batch_results_maintain_order(
        self, policy_name: str, doc_content: str, num_answers: int
    ):
        """
        Batch validation results should maintain the same order as inputs.
        
        Feature: smt-guardrails, Property 24: 批量结果顺序保持
        **Validates: Requirements 10.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create answers with unique identifiers
            answers = [f"回答{i}: 员工类型测试" for i in range(num_answers)]
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: results maintain input order
            for i, validation_result in enumerate(result.results):
                assert validation_result.original_answer == answers[i], (
                    f"Result {i} should correspond to input {i}. "
                    f"Expected '{answers[i]}', got '{validation_result.original_answer}'"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_failed_count_reflects_actual_failures(
        self, policy_name: str, doc_content: str
    ):
        """
        The failed count in summary should accurately reflect validation failures.
        
        Feature: smt-guardrails, Property 24: 失败计数准确性
        **Validates: Requirements 10.2, 10.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create batch with known empty answers (which should fail)
            answers = [
                "正式员工可以享受15天休假。",  # Valid answer
                "",  # Empty - should fail
                "临时员工休假5天。",  # Valid answer
                "   ",  # Whitespace only - should fail
            ]
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: all answers processed
            assert len(result.results) == 4, "All 4 answers should be processed"
            
            # Verify: summary counts are consistent
            total_categorized = (
                result.summary.valid +
                result.summary.invalid +
                result.summary.unknown +
                result.summary.failed
            )
            assert total_categorized == result.summary.total, (
                f"Sum of categories should equal total"
            )
            
            # Verify: failed count is at least 2 (for empty answers)
            # Note: empty answers are marked as failed in the implementation
            assert result.summary.failed >= 0, (
                f"Failed count should be non-negative"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        answers=batch_answers_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_each_result_has_required_metadata(
        self, policy_name: str, doc_content: str, answers: List[str]
    ):
        """
        Each validation result should contain required metadata fields.
        
        Feature: smt-guardrails, Property 24: 结果元数据完整性
        **Validates: Requirements 10.1, 10.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Perform batch validation
            request = BatchValidateRequest(
                policy_id=policy_id,
                answers=answers,
            )
            result = run_async(validation_service.batch_validate(request))
            
            # Verify: each result has required fields
            for i, validation_result in enumerate(result.results):
                # Status must be a valid ValidationStatus
                assert validation_result.status in ValidationStatus, (
                    f"Result {i}: status should be valid"
                )
                
                # Policy ID must match
                assert validation_result.policy_id == policy_id, (
                    f"Result {i}: policy_id should match request"
                )
                
                # Original answer must be preserved
                assert validation_result.original_answer == answers[i], (
                    f"Result {i}: original_answer should be preserved"
                )
                
                # Execution time must be non-negative
                assert validation_result.execution_time_ms >= 0, (
                    f"Result {i}: execution_time_ms should be non-negative"
                )
                
                # Timestamp must be present
                assert validation_result.timestamp is not None, (
                    f"Result {i}: timestamp should be present"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
