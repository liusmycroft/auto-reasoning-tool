"""
Property-based tests for TestService test execution.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the TestService run_test and run_all_tests methods.

**Validates: Requirements 9.1, 9.2, 9.3**

Properties tested:
- Property 21: 测试用例执行一致性 - Test case execution should be consistent (same input produces same result)
- Property 22: 批量测试结果完整性 - Batch test execution results must be complete (one result per test case)
"""

import asyncio
import shutil
import tempfile
from typing import List

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.models import (
    AddDocumentRequest,
    CreatePolicyRequest,
    ValidationStatus,
)
from src.services.policy_service import PolicyService
from src.services.test_service import TestService
from src.services.validation_service import ValidationService
from src.storage.policy_store import PolicyStore
from src.storage.test_case_store import TestCaseStore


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
def case_name_strategy(draw) -> str:
    """Generate a valid test case name."""
    prefix = draw(st.sampled_from(['Test', 'Verify', 'Check', 'Validate']))
    suffix = draw(st.text(
        alphabet=st.characters(whitelist_categories=('L', 'N'), min_codepoint=48),
        min_size=1,
        max_size=15,
    ))
    assume(suffix.strip())
    return f"{prefix}_{suffix.strip()}"


@st.composite
def query_strategy(draw) -> str:
    """Generate a test query (user question)."""
    return draw(st.sampled_from([
        "员工休假政策是什么？",
        "正式员工可以休多少天假？",
        "临时员工的休假规定是什么？",
        "如何申请休假？",
        "休假天数有什么限制？",
    ]))


@st.composite
def content_strategy(draw) -> str:
    """Generate test content (LLM answer to validate)."""
    return draw(st.sampled_from([
        "该员工是正式员工，可以享受15天休假。",
        "作为临时员工，休假天数为5天。",
        "正式员工的休假天数是20天。",
        "临时员工可以享受30天休假。",
        "所有员工都可以无限休假。",
        "今天天气很好。",
        "这是一个测试回答。",
    ]))


@st.composite
def expected_status_strategy(draw) -> ValidationStatus:
    """Generate an expected validation status."""
    return draw(st.sampled_from([
        ValidationStatus.VALID,
        ValidationStatus.INVALID,
        ValidationStatus.SATISFIABLE,
        ValidationStatus.NO_TRANSLATIONS,
    ]))


@st.composite
def confidence_threshold_strategy(draw) -> float:
    """Generate a confidence threshold."""
    return draw(st.floats(min_value=0.5, max_value=1.0, allow_nan=False, allow_infinity=False))


@st.composite
def case_data_strategy(draw) -> dict:
    """Generate complete test case data."""
    return {
        "name": draw(case_name_strategy()),
        "query": draw(query_strategy()),
        "content": draw(content_strategy()),
        "expected_status": draw(expected_status_strategy()),
        "confidence_threshold": draw(confidence_threshold_strategy()),
    }


@st.composite
def multiple_test_cases_strategy(draw, min_size: int = 1, max_size: int = 5) -> List[dict]:
    """Generate multiple test case data."""
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    return [draw(case_data_strategy()) for _ in range(size)]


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


async def create_test_case_for_policy(
    test_service: TestService,
    policy_id: str,
    test_data: dict,
) -> str:
    """Create a test case and return its ID."""
    test_case = await test_service.create_test_case(
        policy_id=policy_id,
        name=test_data["name"],
        query=test_data["query"],
        content=test_data["content"],
        expected_status=test_data["expected_status"],
        confidence_threshold=test_data["confidence_threshold"],
    )
    return test_case.id


# =============================================================================
# Property 21: 测试用例执行一致性
# =============================================================================


class TestProperty21TestCaseExecutionConsistency:
    """
    Property 21: 测试用例执行一致性
    
    对于任意测试用例，运行测试应执行实际验证，且测试结果的实际状态应与验证结果一致。
    
    **Validates: Requirements 9.1, 9.2**
    """

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_data=case_data_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_test_executes_actual_validation(
        self, policy_name: str, doc_content: str, test_data: dict
    ):
        """
        Running a test should execute actual validation and return a result.
        
        Feature: smt-guardrails, Property 21: 测试用例执行一致性
        **Validates: Requirements 9.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test case
            test_case_id = run_async(create_test_case_for_policy(
                test_service, policy_id, test_data
            ))
            
            # Run the test
            result = run_async(test_service.run_test(test_case_id))
            
            # Verify: test result contains validation result
            assert result.validation_result is not None, (
                "Test result must contain a validation result"
            )
            
            # Verify: actual status matches validation result status
            assert result.actual_status == result.validation_result.status, (
                f"Test result actual_status ({result.actual_status}) must match "
                f"validation_result.status ({result.validation_result.status})"
            )
            
            # Verify: test case ID is preserved
            assert result.test_case_id == test_case_id, (
                "Test result must reference the correct test case"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_data=case_data_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_test_preserves_expected_status(
        self, policy_name: str, doc_content: str, test_data: dict
    ):
        """
        Test result should preserve the expected status from the test case.
        
        Feature: smt-guardrails, Property 21: 预期状态保持
        **Validates: Requirements 9.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test case
            test_case_id = run_async(create_test_case_for_policy(
                test_service, policy_id, test_data
            ))
            
            # Run the test
            result = run_async(test_service.run_test(test_case_id))
            
            # Verify: expected status is preserved from test case
            assert result.expected_status == test_data["expected_status"], (
                f"Test result expected_status ({result.expected_status}) must match "
                f"test case expected_status ({test_data['expected_status']})"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_data=case_data_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_test_passed_flag_consistency(
        self, policy_name: str, doc_content: str, test_data: dict
    ):
        """
        Test passed flag should be True iff expected_status equals actual_status.
        
        Feature: smt-guardrails, Property 21: 通过标志一致性
        **Validates: Requirements 9.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test case
            test_case_id = run_async(create_test_case_for_policy(
                test_service, policy_id, test_data
            ))
            
            # Run the test
            result = run_async(test_service.run_test(test_case_id))
            
            # Verify: passed flag is consistent with status comparison
            expected_passed = (result.expected_status == result.actual_status)
            assert result.passed == expected_passed, (
                f"Test passed flag ({result.passed}) must equal "
                f"(expected_status == actual_status) which is {expected_passed}. "
                f"Expected: {result.expected_status}, Actual: {result.actual_status}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_data=case_data_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_test_same_input_same_result(
        self, policy_name: str, doc_content: str, test_data: dict
    ):
        """
        Running the same test case twice should produce the same result.
        
        Feature: smt-guardrails, Property 21: 相同输入相同结果
        **Validates: Requirements 9.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test case
            test_case_id = run_async(create_test_case_for_policy(
                test_service, policy_id, test_data
            ))
            
            # Run the test twice
            result1 = run_async(test_service.run_test(test_case_id))
            result2 = run_async(test_service.run_test(test_case_id))
            
            # Verify: same actual status
            assert result1.actual_status == result2.actual_status, (
                f"Running same test twice should produce same actual_status. "
                f"First: {result1.actual_status}, Second: {result2.actual_status}"
            )
            
            # Verify: same passed flag
            assert result1.passed == result2.passed, (
                f"Running same test twice should produce same passed flag. "
                f"First: {result1.passed}, Second: {result2.passed}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_data=case_data_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_test_validation_result_has_correct_policy_id(
        self, policy_name: str, doc_content: str, test_data: dict
    ):
        """
        Validation result should reference the correct policy ID.
        
        Feature: smt-guardrails, Property 21: 策略ID正确性
        **Validates: Requirements 9.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test case
            test_case_id = run_async(create_test_case_for_policy(
                test_service, policy_id, test_data
            ))
            
            # Run the test
            result = run_async(test_service.run_test(test_case_id))
            
            # Verify: validation result has correct policy ID
            assert result.validation_result.policy_id == policy_id, (
                f"Validation result policy_id ({result.validation_result.policy_id}) "
                f"must match the test case's policy ({policy_id})"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# Property 22: 批量测试结果完整性
# =============================================================================


class TestProperty22BatchTestResultCompleteness:
    """
    Property 22: 批量测试结果完整性
    
    对于任意包含N个测试用例的策略，运行所有测试应返回N个测试结果，
    且汇总的通过数加失败数等于N。
    
    **Validates: Requirements 9.3**
    """

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_returns_one_result_per_test_case(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        For any policy with N test cases, run_all_tests should return exactly N results.
        
        Feature: smt-guardrails, Property 22: 批量测试结果完整性
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: number of results equals number of test cases
            assert len(suite_result.results) == len(test_cases_data), (
                f"Expected {len(test_cases_data)} results, got {len(suite_result.results)}. "
                f"run_all_tests must return one result per test case."
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_total_equals_test_case_count(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        The total_tests in suite result should equal the number of test cases.
        
        Feature: smt-guardrails, Property 22: 总数等于测试用例数
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: total_tests equals test case count
            assert suite_result.total_tests == len(test_cases_data), (
                f"total_tests ({suite_result.total_tests}) should equal "
                f"number of test cases ({len(test_cases_data)})"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_passed_plus_failed_equals_total(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        The sum of passed + failed should equal total_tests.
        
        Feature: smt-guardrails, Property 22: 通过数加失败数等于总数
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: passed + failed = total
            assert suite_result.passed + suite_result.failed == suite_result.total_tests, (
                f"passed ({suite_result.passed}) + failed ({suite_result.failed}) "
                f"should equal total_tests ({suite_result.total_tests})"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_passed_count_matches_results(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        The passed count should match the number of results with passed=True.
        
        Feature: smt-guardrails, Property 22: 通过计数与结果一致
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Count passed results
            actual_passed_count = sum(1 for r in suite_result.results if r.passed)
            
            # Verify: passed count matches
            assert suite_result.passed == actual_passed_count, (
                f"passed count ({suite_result.passed}) should match "
                f"number of results with passed=True ({actual_passed_count})"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_failed_count_matches_results(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        The failed count should match the number of results with passed=False.
        
        Feature: smt-guardrails, Property 22: 失败计数与结果一致
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Count failed results
            actual_failed_count = sum(1 for r in suite_result.results if not r.passed)
            
            # Verify: failed count matches
            assert suite_result.failed == actual_failed_count, (
                f"failed count ({suite_result.failed}) should match "
                f"number of results with passed=False ({actual_failed_count})"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_includes_execution_time(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        Suite result should include non-negative execution time.
        
        Feature: smt-guardrails, Property 22: 执行时间信息
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: execution time is non-negative
            assert suite_result.execution_time_ms >= 0, (
                f"execution_time_ms should be non-negative, got {suite_result.execution_time_ms}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=1, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_policy_id_preserved(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        Suite result should reference the correct policy ID.
        
        Feature: smt-guardrails, Property 22: 策略ID保持
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: policy ID is preserved
            assert suite_result.policy_id == policy_id, (
                f"Suite result policy_id ({suite_result.policy_id}) "
                f"should match the input policy ({policy_id})"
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
    def test_run_all_tests_empty_policy_returns_zero_results(
        self, policy_name: str, doc_content: str
    ):
        """
        Running all tests on a policy with no test cases should return zero results.
        
        Feature: smt-guardrails, Property 22: 空策略返回零结果
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document (no test cases)
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: zero results for empty policy
            assert suite_result.total_tests == 0, (
                f"total_tests should be 0 for policy with no test cases"
            )
            assert suite_result.passed == 0, (
                f"passed should be 0 for policy with no test cases"
            )
            assert suite_result.failed == 0, (
                f"failed should be 0 for policy with no test cases"
            )
            assert len(suite_result.results) == 0, (
                f"results should be empty for policy with no test cases"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_with_rules_strategy(),
        test_cases_data=multiple_test_cases_strategy(min_size=2, max_size=5),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_run_all_tests_each_result_has_validation_result(
        self, policy_name: str, doc_content: str, test_cases_data: List[dict]
    ):
        """
        Each test result should contain a validation result.
        
        Feature: smt-guardrails, Property 22: 每个结果包含验证结果
        **Validates: Requirements 9.3**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            # Setup services
            policy_store = PolicyStore(data_dir=temp_dir)
            test_case_store = TestCaseStore(data_dir=temp_dir)
            policy_service = PolicyService(policy_store=policy_store)
            validation_service = ValidationService(policy_store=policy_store)
            test_service = TestService(
                test_case_store=test_case_store,
                validation_service=validation_service,
            )
            
            # Create policy with document
            policy_id = run_async(create_policy_with_document(
                policy_service, policy_name, doc_content
            ))
            
            # Create test cases
            for test_data in test_cases_data:
                run_async(create_test_case_for_policy(
                    test_service, policy_id, test_data
                ))
            
            # Run all tests
            suite_result = run_async(test_service.run_all_tests(policy_id))
            
            # Verify: each result has a validation result
            for i, result in enumerate(suite_result.results):
                assert result.validation_result is not None, (
                    f"Result {i} should have a validation_result"
                )
                assert result.actual_status == result.validation_result.status, (
                    f"Result {i} actual_status should match validation_result.status"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
