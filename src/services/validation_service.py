"""
ValidationService - 验证服务

This module implements the ValidationService class for validating LLM answers
against policy rules, supporting both single and batch validation with
concurrency control.

Requirements:
- 10.1: WHEN 用户提交多个回答进行批量验证 THEN 系统 SHALL 并行处理并返回所有结果
- 10.2: WHEN 批量验证中某个回答验证失败 THEN 系统 SHALL 继续处理其他回答并在结果中标记失败项
- 10.3: THE 批量验证 SHALL 支持设置最大并发数限制
- 10.4: THE 批量验证结果 SHALL 包含成功数、失败数和总耗时的汇总信息
"""

import asyncio
import logging
import time
from datetime import datetime
from typing import List, Optional

from src.core.answer_analyzer import AnswerAnalyzer, AnswerAnalyzerError
from src.core.logging_config import OperationLogger, set_correlation_id, clear_correlation_id

# Configure logger for this module
logger = logging.getLogger(__name__)
from src.core.models import (
    BatchSummary,
    BatchValidateRequest,
    BatchValidationOptions,
    BatchValidationResult,
    Rule,
    ValidateRequest,
    ValidationOptions,
    ValidationResult,
    ValidationStatus,
    Variable,
)
from src.core.validation_engine import ValidationEngine
from src.storage.policy_store import PolicyStore


class ValidationServiceError(Exception):
    """Exception raised when validation service operations fail."""

    def __init__(self, message: str, error_code: str):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)


class ValidationService:
    """
    Service for validating LLM answers against policy rules.
    
    Coordinates PolicyStore, AnswerAnalyzer, and ValidationEngine to
    perform single and batch validations with concurrency control.
    """

    # Default concurrency limit for batch validation
    DEFAULT_MAX_CONCURRENCY = 5

    def __init__(
        self,
        policy_store: Optional[PolicyStore] = None,
        answer_analyzer: Optional[AnswerAnalyzer] = None,
        validation_engine: Optional[ValidationEngine] = None,
    ):
        """
        Initialize ValidationService with dependencies.
        
        Args:
            policy_store: PolicyStore instance (creates default if None)
            answer_analyzer: AnswerAnalyzer instance (creates default if None)
            validation_engine: ValidationEngine instance (creates default if None)
        """
        self.policy_store = policy_store or PolicyStore()
        self.answer_analyzer = answer_analyzer or AnswerAnalyzer()
        self.validation_engine = validation_engine or ValidationEngine()

    async def _get_policy_data(
        self, policy_id: str
    ) -> tuple[List[Variable], List[Rule]]:
        """
        Get policy variables and rules from the store.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            Tuple of (variables, rules)
            
        Raises:
            ValidationServiceError: If policy not found
        """
        # Verify policy exists
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise ValidationServiceError(
                f"Policy not found: {policy_id}",
                "VAL_POLICY_NOT_FOUND",
            )
        
        # Get variables and rules
        stored_variables = await self.policy_store.get_variables_by_policy(policy_id)
        stored_rules = await self.policy_store.get_rules_by_policy(policy_id)
        
        # Extract Variable and Rule objects
        variables = [sv.variable for sv in stored_variables]
        rules = [sr.rule for sr in stored_rules]
        
        return variables, rules

    async def validate(self, request: ValidateRequest) -> ValidationResult:
        """
        Validate a single LLM answer against policy rules.
        
        Coordinates:
        1. PolicyStore - to get policy rules and variables
        2. AnswerAnalyzer - to analyze LLM answer and generate variable assignments
        3. ValidationEngine - to execute SMT validation
        
        Args:
            request: ValidateRequest with policy_id, answer, and optional options
            
        Returns:
            ValidationResult with validation status and details
            
        Raises:
            ValidationServiceError: If policy not found or answer is empty
        """
        # Create operation logger for detailed tracking
        op_logger = OperationLogger(
            logger, "validate",
            policy_id=request.policy_id,
            answer_length=len(request.answer) if request.answer else 0
        )
        op_logger.start()
        
        start_time = time.time()
        
        try:
            # Validate input
            if not request.answer or not request.answer.strip():
                logger.warning(f"Validation failed: empty answer for policy_id={request.policy_id}")
                raise ValidationServiceError(
                    "Answer content cannot be empty",
                    "VAL_EMPTY_ANSWER",
                )
            
            # Get options with defaults
            options = request.options or ValidationOptions()
            logger.debug(f"Validation options: timeout={options.timeout_ms}ms, confidence_threshold={options.confidence_threshold}, include_debug={options.include_debug_info}")
            
            # Get policy data
            op_logger.step("load_policy", "Loading policy data from store")
            variables, rules = await self._get_policy_data(request.policy_id)
            logger.info(f"Policy data loaded: policy_id={request.policy_id}, variables={len(variables)}, rules={len(rules)}")
            
            # Get policy SMT code
            op_logger.step("load_smt", "Loading policy SMT code")
            policy_smt = await self.policy_store.get_policy_smt(request.policy_id)
            logger.info(f"Policy SMT loaded: declarations={len(policy_smt.declarations)}, assertions={len(policy_smt.assertions)}")
            
            # Log all policy variables with SMT declarations
            logger.info("========== 策略变量列表 ==========")
            for i, var in enumerate(variables):
                smt_decl = policy_smt.declarations[i] if i < len(policy_smt.declarations) else "N/A"
                logger.info(f"  变量[{i+1}] {var.name} ({var.type.value}): {var.description} | SMT: {smt_decl}")
            
            # Log all policy rules with SMT assertions
            logger.info("========== 策略规则列表 ==========")
            for i, rule in enumerate(rules):
                smt_assertion = policy_smt.assertions[i] if i < len(policy_smt.assertions) else "N/A"
                logger.info(f"  规则[{i+1}] [{rule.type.value}] {rule.source_text}")
                logger.info(f"    SMT-LIB: {smt_assertion}")
            
            # Analyze the answer
            op_logger.step("analyze_answer", "Analyzing LLM answer", answer_preview=request.answer[:100])
            try:
                analysis_result = self.answer_analyzer.analyze(
                    answer=request.answer.strip(),
                    variables=variables,
                )
                logger.info(
                    f"Answer analysis completed: assignments={len(analysis_result.assignments)}, "
                    f"smt_assertions={len(analysis_result.smt_assertions)}, "
                    f"unrecognized_parts={len(analysis_result.unrecognized_parts)}, "
                    f"overall_confidence={analysis_result.overall_confidence:.3f}"
                )
                
                # Log each assignment for debugging
                for assignment in analysis_result.assignments:
                    logger.info(
                        f"  变量赋值: {assignment.variable_name} = {assignment.value} "
                        f"(置信度={assignment.confidence:.2f})"
                    )
                
                # Log the SMT assertions generated from the LLM answer
                logger.info("========== LLM回答转换后的SMT-LIB断言 ==========")
                for i, smt_assertion in enumerate(analysis_result.smt_assertions):
                    logger.info(f"  回答断言[{i+1}]: {smt_assertion}")
            except AnswerAnalyzerError as e:
                logger.error(f"Answer analysis error: {e}", exc_info=True)
                raise ValidationServiceError(str(e), "VAL_ANALYSIS_ERROR")
            
            # Execute validation
            op_logger.step("execute_validation", "Executing SMT validation")
            result = await self.validation_engine.validate(
                policy_id=request.policy_id,
                policy_smt=policy_smt,
                rules=rules,
                analysis_result=analysis_result,
                original_answer=request.answer,
                options=options,
            )
            
            elapsed_time = (time.time() - start_time) * 1000
            
            # Log detailed result
            op_logger.complete(
                status=result.status.value,
                findings_count=len(result.findings),
                violated_rules_count=len(result.violated_rules),
                hallucinations_count=len(result.hallucinated_statements),
                execution_time_ms=f"{elapsed_time:.2f}"
            )
            
            # Log findings details
            if result.findings:
                for finding in result.findings:
                    logger.debug(
                        f"Finding: type={finding.type.value}, text='{finding.text[:50]}...', "
                        f"result={finding.result.value}, confidence={finding.confidence:.2f}"
                    )
            
            # Log violated rules
            if result.violated_rules:
                for rule in result.violated_rules:
                    logger.warning(f"Violated rule: {rule.rule_id} - {rule.rule_text[:100]}")
            
            return result
            
        except ValidationServiceError:
            raise
        except Exception as e:
            op_logger.fail(e)
            raise

    async def _validate_single_answer(
        self,
        policy_id: str,
        answer: str,
        variables: List[Variable],
        rules: List[Rule],
        options: ValidationOptions,
        index: int,
    ) -> tuple[int, ValidationResult, bool]:
        """
        Validate a single answer in batch context.
        
        This method handles errors gracefully to support requirement 10.2:
        failures in one answer don't affect others.
        
        Args:
            policy_id: Policy ID
            answer: Answer to validate
            variables: Policy variables
            rules: Policy rules
            options: Validation options
            index: Index of this answer in the batch
            
        Returns:
            Tuple of (index, result, is_failed)
        """
        start_time = time.time()
        is_failed = False
        
        try:
            # Validate empty answer
            if not answer or not answer.strip():
                execution_time_ms = int((time.time() - start_time) * 1000)
                result = ValidationResult(
                    status=ValidationStatus.NO_TRANSLATIONS,
                    policy_id=policy_id,
                    original_answer=answer or "",
                    confidence_threshold=options.confidence_threshold,
                    findings=[],
                    violated_rules=[],
                    hallucinated_statements=[],
                    explanation="Answer content is empty",
                    execution_time_ms=execution_time_ms,
                    timestamp=datetime.now(),
                    debug_info=None,
                )
                is_failed = True
                return (index, result, is_failed)
            
            # Get policy SMT code
            policy_smt = await self.policy_store.get_policy_smt(policy_id)
            
            # Analyze the answer
            analysis_result = self.answer_analyzer.analyze(
                answer=answer.strip(),
                variables=variables,
            )
            
            # Execute validation
            result = await self.validation_engine.validate(
                policy_id=policy_id,
                policy_smt=policy_smt,
                rules=rules,
                analysis_result=analysis_result,
                original_answer=answer,
                options=options,
            )
            
            return (index, result, is_failed)
            
        except Exception as e:
            # Handle any error gracefully - mark as failed but continue
            # Requirement 10.2: continue processing other answers
            execution_time_ms = int((time.time() - start_time) * 1000)
            result = ValidationResult(
                status=ValidationStatus.IMPOSSIBLE,
                policy_id=policy_id,
                original_answer=answer or "",
                confidence_threshold=options.confidence_threshold,
                findings=[],
                violated_rules=[],
                hallucinated_statements=[],
                explanation=f"Validation failed: {str(e)}",
                execution_time_ms=execution_time_ms,
                timestamp=datetime.now(),
                debug_info=None,
            )
            is_failed = True
            return (index, result, is_failed)

    async def batch_validate(
        self, request: BatchValidateRequest
    ) -> BatchValidationResult:
        """
        Validate multiple LLM answers in batch with concurrency control.
        
        Requirement 10.1: WHEN 用户提交多个回答进行批量验证 
        THEN 系统 SHALL 并行处理并返回所有结果
        
        Requirement 10.2: WHEN 批量验证中某个回答验证失败 
        THEN 系统 SHALL 继续处理其他回答并在结果中标记失败项
        
        Requirement 10.3: THE 批量验证 SHALL 支持设置最大并发数限制
        
        Requirement 10.4: THE 批量验证结果 SHALL 包含成功数、失败数和总耗时的汇总信息
        
        Args:
            request: BatchValidateRequest with policy_id, answers, and optional options
            
        Returns:
            BatchValidationResult with all results and summary
            
        Raises:
            ValidationServiceError: If policy not found
        """
        batch_start_time = time.time()
        
        # Create operation logger
        op_logger = OperationLogger(
            logger, "batch_validate",
            policy_id=request.policy_id,
            answers_count=len(request.answers)
        )
        op_logger.start()
        
        # Get options with defaults
        options = request.options or BatchValidationOptions()
        max_concurrency = getattr(options, 'max_concurrency', self.DEFAULT_MAX_CONCURRENCY)
        
        # Ensure max_concurrency is at least 1
        max_concurrency = max(1, max_concurrency)
        logger.info(
            f"Batch validation started: policy_id={request.policy_id}, "
            f"answers={len(request.answers)}, max_concurrency={max_concurrency}, "
            f"timeout={options.timeout_ms}ms, confidence_threshold={options.confidence_threshold}"
        )
        
        # Get policy data once for all validations
        op_logger.step("load_policy", "Loading policy data for batch")
        variables, rules = await self._get_policy_data(request.policy_id)
        logger.info(f"Policy data loaded for batch: variables={len(variables)}, rules={len(rules)}")
        
        # Create base validation options (without max_concurrency)
        base_options = ValidationOptions(
            timeout_ms=options.timeout_ms,
            include_debug_info=options.include_debug_info,
            confidence_threshold=options.confidence_threshold,
        )
        
        # Create semaphore for concurrency control (Requirement 10.3)
        semaphore = asyncio.Semaphore(max_concurrency)
        
        async def validate_with_semaphore(index: int, answer: str):
            """Wrapper to apply semaphore for concurrency control."""
            async with semaphore:
                logger.debug(f"Processing batch answer {index + 1}/{len(request.answers)}, length={len(answer)}")
                return await self._validate_single_answer(
                    policy_id=request.policy_id,
                    answer=answer,
                    variables=variables,
                    rules=rules,
                    options=base_options,
                    index=index,
                )
        
        # Create tasks for all answers
        op_logger.step("execute_batch", f"Executing {len(request.answers)} validations")
        tasks = [
            validate_with_semaphore(i, answer)
            for i, answer in enumerate(request.answers)
        ]
        
        # Execute all tasks concurrently (Requirement 10.1)
        # gather with return_exceptions=False since we handle errors in _validate_single_answer
        task_results = await asyncio.gather(*tasks)
        
        # Sort results by original index to maintain order
        task_results.sort(key=lambda x: x[0])
        
        # Extract results and count statistics
        results: List[ValidationResult] = []
        valid_count = 0
        invalid_count = 0
        unknown_count = 0
        failed_count = 0
        
        for index, result, is_failed in task_results:
            results.append(result)
            
            if is_failed:
                # Requirement 10.2: mark failed items
                failed_count += 1
                logger.warning(f"Batch item {index} failed: {result.explanation[:100]}")
            elif result.status == ValidationStatus.VALID:
                valid_count += 1
            elif result.status == ValidationStatus.INVALID:
                invalid_count += 1
                logger.debug(f"Batch item {index} invalid: {len(result.violated_rules)} violated rules")
            else:
                # All other statuses count as unknown
                unknown_count += 1
                logger.debug(f"Batch item {index} status: {result.status.value}")
        
        # Calculate total time (Requirement 10.4)
        total_time_ms = int((time.time() - batch_start_time) * 1000)
        
        # Build summary (Requirement 10.4)
        summary = BatchSummary(
            total=len(request.answers),
            valid=valid_count,
            invalid=invalid_count,
            unknown=unknown_count,
            failed=failed_count,
            total_time_ms=total_time_ms,
        )
        
        op_logger.complete(
            total=summary.total,
            valid=valid_count,
            invalid=invalid_count,
            unknown=unknown_count,
            failed=failed_count,
            total_time_ms=total_time_ms,
            avg_time_per_answer=f"{total_time_ms / len(request.answers):.2f}ms"
        )
        
        return BatchValidationResult(
            results=results,
            summary=summary,
        )
