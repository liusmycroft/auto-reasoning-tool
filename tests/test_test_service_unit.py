"""
Unit tests for TestService.

Tests the TestService class implementation including:
- create_test_case() method
- run_test() method
- run_all_tests() method
- get_test_cases() method
- delete_test_case() method

Requirements tested:
- 9.1: WHEN 用户为策略创建Test_Case THEN 系统 SHALL 存储测试用例的输入问题和预期回答
- 9.2: WHEN 用户运行单个测试用例 THEN 系统 SHALL 执行验证并返回测试结果
- 9.3: WHEN 用户运行策略的所有测试用例 THEN 系统 SHALL 批量执行并返回汇总结果
- 9.4: WHEN 测试结果与预期不符 THEN 系统 SHALL 提供详细的差异说明和可能的原因
- 9.5: THE Test_Case SHALL 支持设置预期的验证结果（VALID/INVALID/UNKNOWN）
- 9.6: WHEN 测试失败 THEN 系统 SHALL 提供调试信息帮助用户定位问题
"""

import pytest
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from src.core.models import (
    DebugInfo,
    Finding,
    FindingType,
    TestCase,
    TestDebugInfo,
    TestResult,
    TestSuiteResult,
    ValidationResult,
    ValidationStatus,
)
from src.services.test_service import TestService, TestServiceError
from src.services.validation_service import ValidationServiceError
from src.storage.test_case_store import TestCaseStore


@pytest.fixture
def temp_data_dir():
    """Create a temporary data directory for tests."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def test_case_store(temp_data_dir):
    """Create a TestCaseStore with temporary directory."""
    return TestCaseStore(data_dir=temp_data_dir)


@pytest.fixture
def mock_validation_service():
    """Create a mock ValidationService."""
    return MagicMock()


@pytest.fixture
def test_service(test_case_store, mock_validation_service):
    """Create a TestService with mocked dependencies."""
    return TestService(
        test_case_store=test_case_store,
        validation_service=mock_validation_service,
    )


@pytest.fixture
def setup_policy(temp_data_dir):
    """Create a policy directory structure for testing."""
    policy_id = "test-policy-123"
    policy_dir = Path(temp_data_dir) / "policies" / policy_id
    policy_dir.mkdir(parents=True, exist_ok=True)
    
    # Create policy.json
    import json
    policy_data = {
        "id": policy_id,
        "name": "Test Policy",
        "description": "A test policy",
        "documents": [],
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
    }
    with open(policy_dir / "policy.json", "w") as f:
        json.dump(policy_data, f)
    
    return policy_id


class TestCreateTestCase:
    """Tests for create_test_case() method."""

    @pytest.mark.asyncio
    async def test_create_test_case_success(
        self, test_service, setup_policy
    ):
        """
        Test creating a test case successfully.
        
        Requirement 9.1: WHEN 用户为策略创建Test_Case 
        THEN 系统 SHALL 存储测试用例的输入问题和预期回答
        """
        policy_id = setup_policy
        
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Valid Response",
            query="What is the employee vacation policy?",
            content="Full-time employees get 15 days of vacation.",
            expected_status=ValidationStatus.VALID,
            confidence_threshold=0.8,
            description="Test that valid responses are accepted",
        )
        
        assert test_case is not None
        assert test_case.policy_id == policy_id
        assert test_case.name == "Test Valid Response"
        assert test_case.query == "What is the employee vacation policy?"
        assert test_case.content == "Full-time employees get 15 days of vacation."
        assert test_case.expected_status == ValidationStatus.VALID
        assert test_case.confidence_threshold == 0.8
        assert test_case.description == "Test that valid responses are accepted"

    @pytest.mark.asyncio
    async def test_create_test_case_with_invalid_status(
        self, test_service, setup_policy
    ):
        """
        Test creating a test case with INVALID expected status.
        
        Requirement 9.5: THE Test_Case SHALL 支持设置预期的验证结果
        （VALID/INVALID/UNKNOWN）
        """
        policy_id = setup_policy
        
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Invalid Response",
            query="What is the employee vacation policy?",
            content="All employees get 100 days of vacation.",
            expected_status=ValidationStatus.INVALID,
        )
        
        assert test_case.expected_status == ValidationStatus.INVALID

    @pytest.mark.asyncio
    async def test_create_test_case_with_unknown_status(
        self, test_service, setup_policy
    ):
        """
        Test creating a test case with various expected statuses.
        
        Requirement 9.5: THE Test_Case SHALL 支持设置预期的验证结果
        """
        policy_id = setup_policy
        
        # Test with SATISFIABLE status
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Satisfiable Response",
            query="What is the policy?",
            content="Some ambiguous response.",
            expected_status=ValidationStatus.SATISFIABLE,
        )
        
        assert test_case.expected_status == ValidationStatus.SATISFIABLE

    @pytest.mark.asyncio
    async def test_create_test_case_policy_not_found(self, test_service):
        """Test creating a test case for non-existent policy."""
        with pytest.raises(TestServiceError) as exc_info:
            await test_service.create_test_case(
                policy_id="non-existent-policy",
                name="Test",
                query="Query",
                content="Content",
                expected_status=ValidationStatus.VALID,
            )
        
        assert exc_info.value.error_code == "TEST_POLICY_NOT_FOUND"


class TestRunTest:
    """Tests for run_test() method."""

    @pytest.mark.asyncio
    async def test_run_test_passed(
        self, test_service, setup_policy, mock_validation_service
    ):
        """
        Test running a test that passes.
        
        Requirement 9.2: WHEN 用户运行单个测试用例 
        THEN 系统 SHALL 执行验证并返回测试结果
        """
        policy_id = setup_policy
        
        # Create a test case
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Valid",
            query="Query",
            content="Valid content",
            expected_status=ValidationStatus.VALID,
        )
        
        # Mock validation result that matches expected status
        mock_validation_result = ValidationResult(
            status=ValidationStatus.VALID,
            policy_id=policy_id,
            original_answer="Valid content",
            confidence_threshold=0.8,
            findings=[],
            violated_rules=[],
            hallucinated_statements=[],
            explanation="All statements are valid",
            execution_time_ms=100,
            timestamp=datetime.now(),
        )
        mock_validation_service.validate = AsyncMock(return_value=mock_validation_result)
        
        # Run the test
        result = await test_service.run_test(test_case.id)
        
        assert result.passed is True
        assert result.expected_status == ValidationStatus.VALID
        assert result.actual_status == ValidationStatus.VALID
        assert result.diff_explanation is None
        assert result.debug_info is None

    @pytest.mark.asyncio
    async def test_run_test_failed_with_diff_explanation(
        self, test_service, setup_policy, mock_validation_service
    ):
        """
        Test running a test that fails and provides diff explanation.
        
        Requirement 9.4: WHEN 测试结果与预期不符 
        THEN 系统 SHALL 提供详细的差异说明和可能的原因
        """
        policy_id = setup_policy
        
        # Create a test case expecting VALID
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Expected Valid",
            query="Query",
            content="Content that should be valid",
            expected_status=ValidationStatus.VALID,
        )
        
        # Mock validation result that returns INVALID (mismatch)
        mock_validation_result = ValidationResult(
            status=ValidationStatus.INVALID,
            policy_id=policy_id,
            original_answer="Content that should be valid",
            confidence_threshold=0.8,
            findings=[],
            violated_rules=[],
            hallucinated_statements=[],
            explanation="Statement contradicts policy rules",
            execution_time_ms=100,
            timestamp=datetime.now(),
        )
        mock_validation_service.validate = AsyncMock(return_value=mock_validation_result)
        
        # Run the test
        result = await test_service.run_test(test_case.id)
        
        assert result.passed is False
        assert result.expected_status == ValidationStatus.VALID
        assert result.actual_status == ValidationStatus.INVALID
        assert result.diff_explanation is not None
        assert "Expected status: VALID" in result.diff_explanation
        assert "Actual status: INVALID" in result.diff_explanation
        assert "Possible causes:" in result.diff_explanation

    @pytest.mark.asyncio
    async def test_run_test_failed_with_debug_info(
        self, test_service, setup_policy, mock_validation_service
    ):
        """
        Test running a test that fails and provides debug info.
        
        Requirement 9.6: WHEN 测试失败 
        THEN 系统 SHALL 提供调试信息帮助用户定位问题
        """
        policy_id = setup_policy
        
        # Create a test case
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Debug Info",
            query="Query",
            content="Content",
            expected_status=ValidationStatus.VALID,
        )
        
        # Mock validation result with findings
        mock_finding = Finding(
            id="finding-1",
            type=FindingType.CLAIM,
            text="Some claim",
            result=ValidationStatus.INVALID,
            confidence=0.9,
            assignments=[],
            supporting_rules=[],
        )
        mock_validation_result = ValidationResult(
            status=ValidationStatus.INVALID,
            policy_id=policy_id,
            original_answer="Content",
            confidence_threshold=0.8,
            findings=[mock_finding],
            violated_rules=[],
            hallucinated_statements=[],
            explanation="Validation failed",
            execution_time_ms=100,
            timestamp=datetime.now(),
        )
        mock_validation_service.validate = AsyncMock(return_value=mock_validation_result)
        
        # Run the test
        result = await test_service.run_test(test_case.id)
        
        assert result.passed is False
        assert result.debug_info is not None
        assert isinstance(result.debug_info, TestDebugInfo)
        assert "findings" in result.debug_info.translation_details.lower()

    @pytest.mark.asyncio
    async def test_run_test_not_found(self, test_service):
        """Test running a non-existent test case."""
        with pytest.raises(TestServiceError) as exc_info:
            await test_service.run_test("non-existent-test-id")
        
        assert exc_info.value.error_code == "TEST_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_run_test_validation_error(
        self, test_service, setup_policy, mock_validation_service
    ):
        """Test handling validation service errors."""
        policy_id = setup_policy
        
        # Create a test case
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Validation Error",
            query="Query",
            content="Content",
            expected_status=ValidationStatus.VALID,
        )
        
        # Mock validation service to raise an error
        mock_validation_service.validate = AsyncMock(
            side_effect=ValidationServiceError("Policy not found", "VAL_POLICY_NOT_FOUND")
        )
        
        with pytest.raises(TestServiceError) as exc_info:
            await test_service.run_test(test_case.id)
        
        assert exc_info.value.error_code == "TEST_EXECUTION_ERROR"


class TestRunAllTests:
    """Tests for run_all_tests() method."""

    @pytest.mark.asyncio
    async def test_run_all_tests_success(
        self, test_service, setup_policy, mock_validation_service
    ):
        """
        Test running all tests for a policy.
        
        Requirement 9.3: WHEN 用户运行策略的所有测试用例 
        THEN 系统 SHALL 批量执行并返回汇总结果
        """
        policy_id = setup_policy
        
        # Create multiple test cases
        await test_service.create_test_case(
            policy_id=policy_id,
            name="Test 1",
            query="Query 1",
            content="Content 1",
            expected_status=ValidationStatus.VALID,
        )
        await test_service.create_test_case(
            policy_id=policy_id,
            name="Test 2",
            query="Query 2",
            content="Content 2",
            expected_status=ValidationStatus.INVALID,
        )
        
        # Mock validation results
        def mock_validate(request):
            if "Content 1" in request.answer:
                return ValidationResult(
                    status=ValidationStatus.VALID,
                    policy_id=policy_id,
                    original_answer=request.answer,
                    confidence_threshold=0.8,
                    findings=[],
                    violated_rules=[],
                    hallucinated_statements=[],
                    explanation="Valid",
                    execution_time_ms=50,
                    timestamp=datetime.now(),
                )
            else:
                return ValidationResult(
                    status=ValidationStatus.INVALID,
                    policy_id=policy_id,
                    original_answer=request.answer,
                    confidence_threshold=0.8,
                    findings=[],
                    violated_rules=[],
                    hallucinated_statements=[],
                    explanation="Invalid",
                    execution_time_ms=50,
                    timestamp=datetime.now(),
                )
        
        mock_validation_service.validate = AsyncMock(side_effect=mock_validate)
        
        # Run all tests
        suite_result = await test_service.run_all_tests(policy_id)
        
        assert suite_result.policy_id == policy_id
        assert suite_result.total_tests == 2
        assert suite_result.passed == 2  # Both should pass (expected matches actual)
        assert suite_result.failed == 0
        assert len(suite_result.results) == 2
        assert suite_result.execution_time_ms >= 0

    @pytest.mark.asyncio
    async def test_run_all_tests_mixed_results(
        self, test_service, setup_policy, mock_validation_service
    ):
        """Test running all tests with mixed pass/fail results."""
        policy_id = setup_policy
        
        # Create test cases with different expected outcomes
        await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Pass",
            query="Query",
            content="Pass content",
            expected_status=ValidationStatus.VALID,
        )
        await test_service.create_test_case(
            policy_id=policy_id,
            name="Test Fail",
            query="Query",
            content="Fail content",
            expected_status=ValidationStatus.VALID,  # Expects VALID but will get INVALID
        )
        
        # Mock validation results
        def mock_validate(request):
            if "Pass" in request.answer:
                return ValidationResult(
                    status=ValidationStatus.VALID,
                    policy_id=policy_id,
                    original_answer=request.answer,
                    confidence_threshold=0.8,
                    findings=[],
                    violated_rules=[],
                    hallucinated_statements=[],
                    explanation="Valid",
                    execution_time_ms=50,
                    timestamp=datetime.now(),
                )
            else:
                return ValidationResult(
                    status=ValidationStatus.INVALID,  # Mismatch with expected
                    policy_id=policy_id,
                    original_answer=request.answer,
                    confidence_threshold=0.8,
                    findings=[],
                    violated_rules=[],
                    hallucinated_statements=[],
                    explanation="Invalid",
                    execution_time_ms=50,
                    timestamp=datetime.now(),
                )
        
        mock_validation_service.validate = AsyncMock(side_effect=mock_validate)
        
        # Run all tests
        suite_result = await test_service.run_all_tests(policy_id)
        
        assert suite_result.total_tests == 2
        assert suite_result.passed == 1
        assert suite_result.failed == 1

    @pytest.mark.asyncio
    async def test_run_all_tests_empty_policy(self, test_service, setup_policy):
        """Test running all tests for a policy with no test cases."""
        policy_id = setup_policy
        
        suite_result = await test_service.run_all_tests(policy_id)
        
        assert suite_result.total_tests == 0
        assert suite_result.passed == 0
        assert suite_result.failed == 0
        assert len(suite_result.results) == 0


class TestGetTestCases:
    """Tests for get_test_cases() method."""

    @pytest.mark.asyncio
    async def test_get_test_cases(self, test_service, setup_policy):
        """Test getting all test cases for a policy."""
        policy_id = setup_policy
        
        # Create test cases
        await test_service.create_test_case(
            policy_id=policy_id,
            name="Test 1",
            query="Query 1",
            content="Content 1",
            expected_status=ValidationStatus.VALID,
        )
        await test_service.create_test_case(
            policy_id=policy_id,
            name="Test 2",
            query="Query 2",
            content="Content 2",
            expected_status=ValidationStatus.INVALID,
        )
        
        # Get test cases
        test_cases = await test_service.get_test_cases(policy_id)
        
        assert len(test_cases) == 2
        names = {tc.name for tc in test_cases}
        assert "Test 1" in names
        assert "Test 2" in names

    @pytest.mark.asyncio
    async def test_get_test_cases_empty(self, test_service, setup_policy):
        """Test getting test cases for a policy with no tests."""
        policy_id = setup_policy
        
        test_cases = await test_service.get_test_cases(policy_id)
        
        assert len(test_cases) == 0


class TestDeleteTestCase:
    """Tests for delete_test_case() method."""

    @pytest.mark.asyncio
    async def test_delete_test_case(self, test_service, setup_policy):
        """Test deleting a test case."""
        policy_id = setup_policy
        
        # Create a test case
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test to Delete",
            query="Query",
            content="Content",
            expected_status=ValidationStatus.VALID,
        )
        
        # Verify it exists
        test_cases = await test_service.get_test_cases(policy_id)
        assert len(test_cases) == 1
        
        # Delete it
        await test_service.delete_test_case(test_case.id)
        
        # Verify it's gone
        test_cases = await test_service.get_test_cases(policy_id)
        assert len(test_cases) == 0

    @pytest.mark.asyncio
    async def test_delete_test_case_not_found(self, test_service):
        """Test deleting a non-existent test case."""
        with pytest.raises(TestServiceError) as exc_info:
            await test_service.delete_test_case("non-existent-id")
        
        assert exc_info.value.error_code == "TEST_NOT_FOUND"


class TestDiffExplanation:
    """Tests for diff explanation generation."""

    @pytest.mark.asyncio
    async def test_diff_explanation_valid_to_invalid(
        self, test_service, setup_policy, mock_validation_service
    ):
        """Test diff explanation when expected VALID but got INVALID."""
        policy_id = setup_policy
        
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test",
            query="Query",
            content="Content",
            expected_status=ValidationStatus.VALID,
        )
        
        mock_validation_result = ValidationResult(
            status=ValidationStatus.INVALID,
            policy_id=policy_id,
            original_answer="Content",
            confidence_threshold=0.8,
            findings=[],
            violated_rules=[],
            hallucinated_statements=[],
            explanation="Contradicts rules",
            execution_time_ms=100,
            timestamp=datetime.now(),
        )
        mock_validation_service.validate = AsyncMock(return_value=mock_validation_result)
        
        result = await test_service.run_test(test_case.id)
        
        assert "contradict" in result.diff_explanation.lower()

    @pytest.mark.asyncio
    async def test_diff_explanation_no_translations(
        self, test_service, setup_policy, mock_validation_service
    ):
        """Test diff explanation when result is NO_TRANSLATIONS."""
        policy_id = setup_policy
        
        test_case = await test_service.create_test_case(
            policy_id=policy_id,
            name="Test",
            query="Query",
            content="Content",
            expected_status=ValidationStatus.VALID,
        )
        
        mock_validation_result = ValidationResult(
            status=ValidationStatus.NO_TRANSLATIONS,
            policy_id=policy_id,
            original_answer="Content",
            confidence_threshold=0.8,
            findings=[],
            violated_rules=[],
            hallucinated_statements=[],
            explanation="No translations found",
            execution_time_ms=100,
            timestamp=datetime.now(),
        )
        mock_validation_service.validate = AsyncMock(return_value=mock_validation_result)
        
        result = await test_service.run_test(test_case.id)
        
        assert "variable" in result.diff_explanation.lower()
