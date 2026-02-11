"""
TestService - 测试服务

This module implements the TestService class for managing and executing
policy test cases.

Requirements:
- 9.1: WHEN 用户为策略创建Test_Case THEN 系统 SHALL 存储测试用例的输入问题和预期回答
- 9.2: WHEN 用户运行单个测试用例 THEN 系统 SHALL 执行验证并返回测试结果
- 9.3: WHEN 用户运行策略的所有测试用例 THEN 系统 SHALL 批量执行并返回汇总结果
- 9.4: WHEN 测试结果与预期不符 THEN 系统 SHALL 提供详细的差异说明和可能的原因
- 9.5: THE Test_Case SHALL 支持设置预期的验证结果（VALID/INVALID/UNKNOWN）
- 9.6: WHEN 测试失败 THEN 系统 SHALL 提供调试信息帮助用户定位问题
"""

import logging
import time
from typing import List, Optional

# Configure logger for this module
logger = logging.getLogger(__name__)

from src.core.models import (
    TestCase,
    TestDebugInfo,
    TestResult,
    TestSuiteResult,
    ValidateRequest,
    ValidationOptions,
    ValidationStatus,
)
from src.services.validation_service import ValidationService, ValidationServiceError
from src.storage.test_case_store import TestCaseStore


class TestServiceError(Exception):
    """Exception raised when test service operations fail."""

    def __init__(self, message: str, error_code: str):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)


class TestService:
    """
    Service for managing and executing policy test cases.
    
    Coordinates:
    - TestCaseStore: to manage test case persistence
    - ValidationService: to execute validations for tests
    """

    def __init__(
        self,
        test_case_store: Optional[TestCaseStore] = None,
        validation_service: Optional[ValidationService] = None,
    ):
        """
        Initialize TestService with dependencies.
        
        Args:
            test_case_store: TestCaseStore instance (creates default if None)
            validation_service: ValidationService instance (creates default if None)
        """
        self.test_case_store = test_case_store or TestCaseStore()
        self.validation_service = validation_service or ValidationService()

    async def create_test_case(
        self,
        policy_id: str,
        name: str,
        query: str,
        content: str,
        expected_status: ValidationStatus,
        confidence_threshold: float = 0.8,
        description: Optional[str] = None,
    ) -> TestCase:
        """
        Create a new test case for a policy.
        
        Requirement 9.1: WHEN 用户为策略创建Test_Case 
        THEN 系统 SHALL 存储测试用例的输入问题和预期回答
        
        Requirement 9.5: THE Test_Case SHALL 支持设置预期的验证结果
        （VALID/INVALID/UNKNOWN）
        
        Args:
            policy_id: Policy ID to associate the test case with
            name: Name of the test case
            query: User question (input)
            content: Expected response (LLM answer to validate)
            expected_status: Expected validation status (VALID/INVALID/UNKNOWN etc.)
            confidence_threshold: Confidence threshold for validation (default 0.8)
            description: Optional description of the test case
            
        Returns:
            Created TestCase object
            
        Raises:
            TestServiceError: If policy not found or validation fails
        """
        logger.info(f"Creating test case: policy_id={policy_id}, name='{name}', expected_status={expected_status.value}")
        try:
            test_case = await self.test_case_store.create_test_case(
                policy_id=policy_id,
                name=name,
                query=query,
                content=content,
                expected_status=expected_status,
                confidence_threshold=confidence_threshold,
                description=description,
            )
            logger.info(f"Test case created successfully: id={test_case.id}")
            return test_case
        except ValueError as e:
            logger.error(f"Failed to create test case: {e}")
            raise TestServiceError(str(e), "TEST_POLICY_NOT_FOUND")

    async def get_test_cases(self, policy_id: str) -> List[TestCase]:
        """
        Get all test cases for a policy.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            List of TestCase objects
        """
        return await self.test_case_store.get_test_cases_by_policy(policy_id)

    async def delete_test_case(self, test_case_id: str) -> None:
        """
        Delete a test case.
        
        Args:
            test_case_id: Test case ID
            
        Raises:
            TestServiceError: If test case not found
        """
        logger.info(f"Deleting test case: id={test_case_id}")
        try:
            await self.test_case_store.delete_test_case(test_case_id)
            logger.info(f"Test case deleted successfully: id={test_case_id}")
        except ValueError as e:
            logger.error(f"Failed to delete test case: {e}")
            raise TestServiceError(str(e), "TEST_NOT_FOUND")

    def _generate_diff_explanation(
        self,
        expected_status: ValidationStatus,
        actual_status: ValidationStatus,
        validation_explanation: str,
    ) -> str:
        """
        Generate a detailed explanation of the difference between expected and actual results.
        
        Requirement 9.4: WHEN 测试结果与预期不符 
        THEN 系统 SHALL 提供详细的差异说明和可能的原因
        
        Args:
            expected_status: Expected validation status
            actual_status: Actual validation status
            validation_explanation: Explanation from validation result
            
        Returns:
            Detailed diff explanation string
        """
        diff_parts = [
            f"Expected status: {expected_status.value}",
            f"Actual status: {actual_status.value}",
            "",
            "Validation explanation:",
            validation_explanation,
        ]
        
        # Add possible causes based on status mismatch
        possible_causes = []
        
        if expected_status == ValidationStatus.VALID and actual_status == ValidationStatus.INVALID:
            possible_causes = [
                "The answer may contain statements that contradict policy rules",
                "Variable assignments may not match expected values",
                "Policy rules may be more restrictive than expected",
            ]
        elif expected_status == ValidationStatus.INVALID and actual_status == ValidationStatus.VALID:
            possible_causes = [
                "The answer may actually comply with all policy rules",
                "Policy rules may not cover the expected violation case",
                "Variable extraction may have missed relevant content",
            ]
        elif actual_status == ValidationStatus.NO_TRANSLATIONS:
            possible_causes = [
                "The answer content may not relate to any policy variables",
                "Variable definitions may need to be expanded",
                "Translation hints may need to be added to variables",
            ]
        elif actual_status == ValidationStatus.TRANSLATION_AMBIGUOUS:
            possible_causes = [
                "The answer may contain ambiguous statements",
                "Multiple interpretations of the content are possible",
                "Confidence threshold may be too high",
            ]
        elif actual_status == ValidationStatus.TOO_COMPLEX:
            possible_causes = [
                "The validation may have exceeded the timeout limit",
                "The SMT formula may be too complex for the solver",
                "Consider simplifying the policy rules or answer",
            ]
        elif actual_status == ValidationStatus.IMPOSSIBLE:
            possible_causes = [
                "There may be conflicting premises in the answer",
                "Policy rules may have logical conflicts",
                "The answer may contain contradictory statements",
            ]
        else:
            possible_causes = [
                "The validation result differs from expectation",
                "Review the policy rules and test case content",
                "Check if the expected status is correct for this scenario",
            ]
        
        if possible_causes:
            diff_parts.append("")
            diff_parts.append("Possible causes:")
            for cause in possible_causes:
                diff_parts.append(f"  - {cause}")
        
        return "\n".join(diff_parts)

    def _generate_debug_info(
        self,
        validation_result,
        expected_status: ValidationStatus,
        actual_status: ValidationStatus,
    ) -> TestDebugInfo:
        """
        Generate debug information for a failed test.
        
        Requirement 9.6: WHEN 测试失败 
        THEN 系统 SHALL 提供调试信息帮助用户定位问题
        
        Args:
            validation_result: The validation result
            expected_status: Expected validation status
            actual_status: Actual validation status
            
        Returns:
            TestDebugInfo object with debugging details
        """
        # Build translation details
        translation_parts = []
        if validation_result.findings:
            translation_parts.append(f"Found {len(validation_result.findings)} findings:")
            for finding in validation_result.findings:
                translation_parts.append(
                    f"  - [{finding.type.value}] {finding.text} "
                    f"(confidence: {finding.confidence:.2f}, result: {finding.result.value})"
                )
        else:
            translation_parts.append("No findings extracted from the answer")
        
        translation_details = "\n".join(translation_parts)
        
        # Build rule matches
        rule_matches = []
        for finding in validation_result.findings:
            for rule in finding.supporting_rules:
                rule_matches.append(f"{rule.rule_id}: {rule.rule_text}")
        
        if validation_result.violated_rules:
            for violated in validation_result.violated_rules:
                rule_matches.append(f"[VIOLATED] {violated.rule_id}: {violated.rule_text}")
        
        # Build possible causes
        possible_causes = []
        
        if expected_status != actual_status:
            if actual_status == ValidationStatus.NO_TRANSLATIONS:
                possible_causes.append(
                    "No variable assignments could be extracted from the answer"
                )
                possible_causes.append(
                    "Check if the answer content matches any variable definitions"
                )
            elif actual_status == ValidationStatus.TRANSLATION_AMBIGUOUS:
                possible_causes.append(
                    "The translation confidence is below the threshold"
                )
                possible_causes.append(
                    "Consider lowering the confidence threshold or improving variable hints"
                )
            elif actual_status == ValidationStatus.INVALID:
                if validation_result.violated_rules:
                    possible_causes.append(
                        f"Violated {len(validation_result.violated_rules)} rule(s)"
                    )
                if validation_result.hallucinated_statements:
                    possible_causes.append(
                        f"Detected {len(validation_result.hallucinated_statements)} "
                        "hallucinated statement(s)"
                    )
            elif actual_status == ValidationStatus.VALID:
                possible_causes.append(
                    "All statements in the answer comply with policy rules"
                )
                possible_causes.append(
                    "If INVALID was expected, review the policy rules for completeness"
                )
        
        # Add debug info from validation if available
        if validation_result.debug_info:
            possible_causes.append(
                f"SMT solver output: {validation_result.debug_info.smt_output[:200]}..."
                if len(validation_result.debug_info.smt_output) > 200
                else f"SMT solver output: {validation_result.debug_info.smt_output}"
            )
        
        return TestDebugInfo(
            translation_details=translation_details,
            rule_matches=rule_matches,
            possible_causes=possible_causes,
        )

    async def run_test(self, test_case_id: str) -> TestResult:
        """
        Run a single test case.
        
        Requirement 9.2: WHEN 用户运行单个测试用例 
        THEN 系统 SHALL 执行验证并返回测试结果
        
        Requirement 9.4: WHEN 测试结果与预期不符 
        THEN 系统 SHALL 提供详细的差异说明和可能的原因
        
        Requirement 9.6: WHEN 测试失败 
        THEN 系统 SHALL 提供调试信息帮助用户定位问题
        
        Args:
            test_case_id: Test case ID to run
            
        Returns:
            TestResult with validation result and pass/fail status
            
        Raises:
            TestServiceError: If test case not found or validation fails
        """
        logger.info(f"Running test case: id={test_case_id}")
        
        # Get the test case
        test_case = await self.test_case_store.get_test_case(test_case_id)
        if test_case is None:
            logger.error(f"Test case not found: {test_case_id}")
            raise TestServiceError(
                f"Test case not found: {test_case_id}",
                "TEST_NOT_FOUND",
            )
        
        logger.debug(f"Test case loaded: name='{test_case.name}', expected_status={test_case.expected_status.value}")
        
        # Create validation request
        validate_request = ValidateRequest(
            policy_id=test_case.policy_id,
            answer=test_case.content,
            options=ValidationOptions(
                confidence_threshold=test_case.confidence_threshold,
                include_debug_info=True,  # Always include debug info for tests
            ),
        )
        
        # Execute validation
        try:
            logger.debug(f"Executing validation for test case: policy_id={test_case.policy_id}")
            validation_result = await self.validation_service.validate(validate_request)
            logger.debug(f"Validation completed: status={validation_result.status.value}")
        except ValidationServiceError as e:
            logger.error(f"Validation failed for test case {test_case_id}: {e.message}")
            raise TestServiceError(
                f"Validation failed: {e.message}",
                "TEST_EXECUTION_ERROR",
            )
        
        # Determine if test passed
        passed = validation_result.status == test_case.expected_status
        
        if passed:
            logger.info(f"Test case PASSED: id={test_case_id}, status={validation_result.status.value}")
        else:
            logger.warning(f"Test case FAILED: id={test_case_id}, expected={test_case.expected_status.value}, actual={validation_result.status.value}")
        
        # Generate diff explanation and debug info if test failed
        diff_explanation = None
        debug_info = None
        
        if not passed:
            # Requirement 9.4: Provide detailed diff explanation
            diff_explanation = self._generate_diff_explanation(
                expected_status=test_case.expected_status,
                actual_status=validation_result.status,
                validation_explanation=validation_result.explanation,
            )
            
            # Requirement 9.6: Provide debug info
            debug_info = self._generate_debug_info(
                validation_result=validation_result,
                expected_status=test_case.expected_status,
                actual_status=validation_result.status,
            )
        
        return TestResult(
            test_case_id=test_case_id,
            passed=passed,
            expected_status=test_case.expected_status,
            actual_status=validation_result.status,
            validation_result=validation_result,
            findings=validation_result.findings,
            diff_explanation=diff_explanation,
            debug_info=debug_info,
        )

    async def run_all_tests(self, policy_id: str) -> TestSuiteResult:
        """
        Run all test cases for a policy.
        
        Requirement 9.3: WHEN 用户运行策略的所有测试用例 
        THEN 系统 SHALL 批量执行并返回汇总结果
        
        Args:
            policy_id: Policy ID to run tests for
            
        Returns:
            TestSuiteResult with all test results and summary
        """
        logger.info(f"Running all tests for policy: id={policy_id}")
        start_time = time.time()
        
        # Get all test cases for the policy
        test_cases = await self.test_case_store.get_test_cases_by_policy(policy_id)
        logger.info(f"Found {len(test_cases)} test cases for policy {policy_id}")
        
        # Run each test
        results: List[TestResult] = []
        passed_count = 0
        failed_count = 0
        
        for test_case in test_cases:
            try:
                result = await self.run_test(test_case.id)
                results.append(result)
                
                if result.passed:
                    passed_count += 1
                else:
                    failed_count += 1
            except TestServiceError as e:
                # If a test fails to execute, count it as failed
                # but continue with other tests
                logger.error(f"Test execution error for {test_case.id}: {e.message}")
                failed_count += 1
        
        execution_time_ms = int((time.time() - start_time) * 1000)
        
        logger.info(f"Test suite completed: policy_id={policy_id}, total={len(test_cases)}, passed={passed_count}, failed={failed_count}, time={execution_time_ms}ms")
        
        return TestSuiteResult(
            policy_id=policy_id,
            total_tests=len(test_cases),
            passed=passed_count,
            failed=failed_count,
            results=results,
            execution_time_ms=execution_time_ms,
        )
