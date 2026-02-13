"""
Validation Engine for SMT Guardrails.

This module provides the core validation functionality that combines
policy rules with answer assertions and uses the Z3 solver to verify
whether LLM answers comply with defined rules.
"""

import logging
import time
import uuid
from datetime import datetime
from typing import List, Optional, Tuple

# Configure logger for this module
logger = logging.getLogger(__name__)

from src.core.models import (
    AnalysisResult,
    Assignment,
    DebugInfo,
    Finding,
    FindingType,
    HallucinatedStatement,
    Rule,
    SMTCode,
    SolverOptions,
    SolverResult,
    SolverResultType,
    StoredRule,
    SupportingRule,
    ValidationOptions,
    ValidationResult,
    ValidationStatus,
    Variable,
    VariableAssignment,
    ViolatedRule,
)
from src.core.z3_solver import Z3Solver


class ValidationEngineError(Exception):
    """Exception raised for validation engine errors."""
    pass


class ValidationEngine:
    """
    Engine for validating LLM answers against policy rules.
    
    Combines policy SMT-LIB code with answer assertions and uses
    the Z3 solver to check for rule violations. Interprets solver
    results and generates detailed validation findings.
    """

    def __init__(self, solver: Optional[Z3Solver] = None):
        """
        Initialize the ValidationEngine.
        
        Args:
            solver: Optional Z3Solver instance. Creates one if not provided.
        """
        self._solver = solver or Z3Solver()

    def combine_smt(
        self,
        policy_smt: SMTCode,
        answer_assertions: List[str],
    ) -> str:
        """
        Combine policy SMT-LIB code with answer assertions.
        
        Creates a complete SMT-LIB program that includes:
        - Policy declarations (sorts, constants)
        - Policy assertions (rules)
        - Answer assertions (variable assignments from LLM answer)
        - Check-sat command
        
        Args:
            policy_smt: SMT code from the policy (declarations and rule assertions).
            answer_assertions: SMT-LIB assertions from answer analysis.
            
        Returns:
            Complete SMT-LIB code string ready for solver.
        """
        logger.debug(f"Combining SMT code: policy_declarations={len(policy_smt.declarations)}, policy_assertions={len(policy_smt.assertions)}, answer_assertions={len(answer_assertions)}")
        
        parts = [
            "; Combined SMT-LIB code for validation",
            "(set-logic ALL)",
            "",
            "; Policy declarations",
        ]
        
        # Add policy declarations
        for decl in policy_smt.declarations:
            parts.append(decl)
            logger.debug(f"Added declaration: {decl[:80]}...")
        
        parts.append("")
        parts.append("; Policy rules (assertions)")
        
        # Add policy assertions (rules)
        for assertion in policy_smt.assertions:
            parts.append(assertion)
            logger.debug(f"Added policy assertion: {assertion[:80]}...")
        
        parts.append("")
        parts.append("; Answer assertions (from LLM response)")
        
        # Add answer assertions
        for assertion in answer_assertions:
            parts.append(assertion)
            logger.debug(f"Added answer assertion: {assertion}")
        
        parts.append("")
        parts.append("; Check satisfiability")
        parts.append("(check-sat)")
        
        combined = "\n".join(parts)
        logger.debug(f"Combined SMT code length: {len(combined)} characters")
        
        return combined

    def _map_solver_result_to_status(
        self,
        solver_result: SolverResult,
        confidence: float,
        confidence_threshold: float,
    ) -> ValidationStatus:
        """
        Map solver result to validation status.
        
        Implements the 7 validation status mapping logic:
        - SAT -> VALID (if confidence >= threshold) or SATISFIABLE
        - UNSAT -> INVALID
        - UNKNOWN -> TOO_COMPLEX, TRANSLATION_AMBIGUOUS, or other based on reason
        
        Args:
            solver_result: Result from the SMT solver.
            confidence: Overall confidence of the translation.
            confidence_threshold: Minimum confidence threshold.
            
        Returns:
            Appropriate ValidationStatus.
        """
        logger.debug(f"Mapping solver result: type={solver_result.type.value}, confidence={confidence:.3f}, threshold={confidence_threshold}")
        
        if solver_result.type == SolverResultType.SAT:
            # SAT means the answer is consistent with rules
            if confidence >= confidence_threshold:
                logger.debug(f"Result: VALID (SAT with confidence {confidence:.3f} >= {confidence_threshold})")
                return ValidationStatus.VALID
            else:
                # Low confidence means translation might be ambiguous
                logger.debug(f"Result: SATISFIABLE (SAT but confidence {confidence:.3f} < {confidence_threshold})")
                return ValidationStatus.SATISFIABLE
        
        elif solver_result.type == SolverResultType.UNSAT:
            # UNSAT means the answer contradicts the rules
            logger.debug(f"Result: INVALID (UNSAT - answer contradicts rules)")
            return ValidationStatus.INVALID
        
        else:  # UNKNOWN
            reason = solver_result.reason or ""
            reason_lower = reason.lower()
            logger.debug(f"Solver returned UNKNOWN with reason: {reason}")
            
            # Check for timeout
            if "timeout" in reason_lower or "time" in reason_lower:
                logger.debug("Result: TOO_COMPLEX (timeout)")
                return ValidationStatus.TOO_COMPLEX
            
            # Check for complexity issues
            if "complex" in reason_lower or "resource" in reason_lower:
                logger.debug("Result: TOO_COMPLEX (resource/complexity)")
                return ValidationStatus.TOO_COMPLEX
            
            # Check for translation/parsing issues
            if "parse" in reason_lower or "syntax" in reason_lower:
                logger.debug("Result: IMPOSSIBLE (parse/syntax error)")
                return ValidationStatus.IMPOSSIBLE
            
            # Default to TRANSLATION_AMBIGUOUS for other unknown cases
            logger.debug("Result: TRANSLATION_AMBIGUOUS (unknown reason)")
            return ValidationStatus.TRANSLATION_AMBIGUOUS

    def _identify_violated_rules(
        self,
        solver_result: SolverResult,
        rules: List[Rule],
        assignments: List[VariableAssignment],
    ) -> List[ViolatedRule]:
        """
        Identify which rules were violated based on UNSAT core.
        
        Args:
            solver_result: Result from solver (should be UNSAT).
            rules: List of policy rules.
            assignments: Variable assignments from answer.
            
        Returns:
            List of violated rules with explanations.
        """
        violated = []
        
        if solver_result.type != SolverResultType.UNSAT:
            return violated
        
        # If we have UNSAT core, use it to identify specific violations
        unsat_core = solver_result.unsat_core or []
        
        # For now, we'll mark all rules as potentially violated
        # since the combination of rules + answer is unsatisfiable
        for rule in rules:
            # Check if this rule's variables are in the assignments
            rule_vars = set(rule.referenced_variables)
            assigned_vars = {a.variable_name for a in assignments}
            
            if rule_vars & assigned_vars:  # If there's overlap
                explanation = self._generate_violation_explanation(rule, assignments)
                violated.append(ViolatedRule(
                    rule_id=rule.id,
                    rule_text=rule.source_text,
                    explanation=explanation,
                    grounding_source=f"Rule from document: {rule.source_location.document_id}",
                ))
        
        # If no specific rules identified, add a generic violation
        if not violated and rules:
            violated.append(ViolatedRule(
                rule_id=rules[0].id if rules else "unknown",
                rule_text="Policy rules",
                explanation="The answer contradicts one or more policy rules",
                grounding_source="Policy document",
            ))
        
        return violated

    def _generate_violation_explanation(
        self,
        rule: Rule,
        assignments: List[VariableAssignment],
    ) -> str:
        """
        Generate an explanation for why a rule was violated.
        
        Args:
            rule: The violated rule.
            assignments: Variable assignments from answer.
            
        Returns:
            Human-readable explanation string.
        """
        explanation_parts = [f"Rule '{rule.source_text}' was violated."]
        
        # Find relevant assignments
        for var_name in rule.referenced_variables:
            for assignment in assignments:
                if assignment.variable_name == var_name:
                    explanation_parts.append(
                        f"Variable '{var_name}' was assigned value '{assignment.value}' "
                        f"(confidence: {assignment.confidence:.2f})"
                    )
        
        if rule.condition:
            explanation_parts.append(
                f"The rule requires: when {rule.condition.subject} "
                f"{rule.condition.operator.value} {rule.condition.object}, "
                f"then {rule.conclusion.subject} must satisfy the conclusion."
            )
        
        return " ".join(explanation_parts)

    def _identify_hallucinations(
        self,
        solver_result: SolverResult,
        assignments: List[VariableAssignment],
        rules: List[Rule],
    ) -> List[HallucinatedStatement]:
        """
        Identify statements that appear to be hallucinations.
        
        A hallucination is a statement that contradicts the grounding source
        (policy rules) or cannot be verified against it.
        
        Args:
            solver_result: Result from solver.
            assignments: Variable assignments from answer.
            rules: Policy rules.
            
        Returns:
            List of hallucinated statements.
        """
        hallucinations = []
        
        if solver_result.type != SolverResultType.UNSAT:
            return hallucinations
        
        # When UNSAT, some assignments must contradict the rules
        for assignment in assignments:
            # Check if this assignment relates to any rule
            for rule in rules:
                if assignment.variable_name in rule.referenced_variables:
                    # This assignment might be the source of contradiction
                    hallucinations.append(HallucinatedStatement(
                        statement_text=assignment.source_text,
                        reason=f"Statement about '{assignment.variable_name}' "
                               f"(value: {assignment.value}) contradicts policy rule: "
                               f"'{rule.source_text}'",
                        related_grounding_source=rule.source_text,
                    ))
                    break  # One hallucination per assignment
        
        return hallucinations

    def generate_findings(
        self,
        assignments: List[VariableAssignment],
        solver_result: SolverResult,
        rules: List[Rule],
        status: ValidationStatus,
    ) -> List[Finding]:
        """
        Generate findings from validation results.
        
        Creates Finding objects that describe the factual statements
        found in the answer and their validation results.
        
        Args:
            assignments: Variable assignments from answer analysis.
            solver_result: Result from SMT solver.
            rules: Policy rules used in validation.
            status: Overall validation status.
            
        Returns:
            List of Finding objects.
        """
        findings = []
        
        for assignment in assignments:
            # Determine finding type based on context
            # Premises provide context, claims are evaluated for accuracy
            finding_type = FindingType.CLAIM
            
            # Determine result for this specific finding
            if status == ValidationStatus.VALID:
                finding_result = ValidationStatus.VALID
            elif status == ValidationStatus.INVALID:
                # Check if this assignment is involved in the violation
                finding_result = ValidationStatus.INVALID
            else:
                finding_result = status
            
            # Find supporting rules
            supporting_rules = []
            for rule in rules:
                if assignment.variable_name in rule.referenced_variables:
                    supporting_rules.append(SupportingRule(
                        rule_id=rule.id,
                        rule_text=rule.source_text,
                        relevance=f"Rule references variable '{assignment.variable_name}'",
                    ))
            
            # Create assignment objects for the finding
            finding_assignments = [Assignment(
                variable=assignment.variable_name,
                value=assignment.value,
                explanation=assignment.explanation,
            )]
            
            finding = Finding(
                id=str(uuid.uuid4()),
                type=finding_type,
                text=assignment.source_text,
                result=finding_result,
                confidence=assignment.confidence,
                assignments=finding_assignments,
                supporting_rules=supporting_rules,
                logic_statement=f"({assignment.variable_name} = {assignment.value})",
            )
            findings.append(finding)
        
        return findings

    def interpret_result(
        self,
        solver_result: SolverResult,
        rules: List[Rule],
        assignments: List[VariableAssignment],
        confidence: float,
        confidence_threshold: float,
    ) -> Tuple[ValidationStatus, List[ViolatedRule], List[HallucinatedStatement], str]:
        """
        Interpret solver result and generate validation details.
        
        Args:
            solver_result: Result from SMT solver.
            rules: Policy rules.
            assignments: Variable assignments from answer.
            confidence: Overall translation confidence.
            confidence_threshold: Minimum confidence threshold.
            
        Returns:
            Tuple of (status, violated_rules, hallucinations, explanation).
        """
        # Map solver result to validation status
        status = self._map_solver_result_to_status(
            solver_result, confidence, confidence_threshold
        )
        
        # Generate explanation based on status
        if status == ValidationStatus.VALID:
            explanation = "The answer is consistent with all policy rules."
            violated_rules = []
            hallucinations = []
        
        elif status == ValidationStatus.INVALID:
            explanation = "The answer contradicts one or more policy rules."
            violated_rules = self._identify_violated_rules(
                solver_result, rules, assignments
            )
            hallucinations = self._identify_hallucinations(
                solver_result, assignments, rules
            )
        
        elif status == ValidationStatus.SATISFIABLE:
            explanation = (
                "The answer satisfies some rule interpretations but "
                "translation confidence is below threshold."
            )
            violated_rules = []
            hallucinations = []
        
        elif status == ValidationStatus.TOO_COMPLEX:
            explanation = (
                "The validation could not complete within the time limit. "
                "The input may be too complex."
            )
            violated_rules = []
            hallucinations = []
        
        elif status == ValidationStatus.TRANSLATION_AMBIGUOUS:
            explanation = (
                "The translation of the answer to formal logic is ambiguous. "
                "More context may be needed."
            )
            violated_rules = []
            hallucinations = []
        
        elif status == ValidationStatus.IMPOSSIBLE:
            explanation = (
                "Cannot translate the answer. There may be premise conflicts "
                "or policy conflicts."
            )
            violated_rules = []
            hallucinations = []
        
        elif status == ValidationStatus.NO_TRANSLATIONS:
            explanation = (
                "The answer appears unrelated to the policy. "
                "No translations could be generated."
            )
            violated_rules = []
            hallucinations = []
        
        else:
            explanation = "Validation completed with unknown status."
            violated_rules = []
            hallucinations = []
        
        return status, violated_rules, hallucinations, explanation

    async def validate(
        self,
        policy_id: str,
        policy_smt: SMTCode,
        rules: List[Rule],
        analysis_result: AnalysisResult,
        original_answer: str,
        options: Optional[ValidationOptions] = None,
    ) -> ValidationResult:
        """
        Execute validation of an LLM answer against policy rules.
        
        This is the main validation method that:
        1. Combines policy SMT with answer assertions
        2. Calls the Z3 solver
        3. Interprets the result
        4. Generates findings and violation details
        
        Args:
            policy_id: ID of the policy being validated against.
            policy_smt: SMT-LIB code from the policy.
            rules: List of policy rules.
            analysis_result: Result from answer analysis.
            original_answer: The original LLM answer text.
            options: Optional validation options.
            
        Returns:
            ValidationResult with complete validation details.
        """
        if options is None:
            options = ValidationOptions()
        
        logger.info(f"Starting validation: policy_id={policy_id}, rules={len(rules)}, assignments={len(analysis_result.assignments)}")
        start_time = time.time()
        
        # Handle case with no translations
        if not analysis_result.assignments:
            execution_time_ms = int((time.time() - start_time) * 1000)
            logger.warning(f"No translations found for answer: policy_id={policy_id}")
            return ValidationResult(
                status=ValidationStatus.NO_TRANSLATIONS,
                policy_id=policy_id,
                original_answer=original_answer,
                confidence_threshold=options.confidence_threshold,
                findings=[],
                violated_rules=[],
                hallucinated_statements=[],
                explanation="No variable assignments could be extracted from the answer. "
                           "The answer may be unrelated to the policy.",
                execution_time_ms=execution_time_ms,
                timestamp=datetime.now(),
                debug_info=None,
            )
        
        # Combine policy SMT with answer assertions
        logger.info(f"Combining SMT code: {len(policy_smt.declarations)} declarations, {len(policy_smt.assertions)} rule assertions, {len(analysis_result.smt_assertions)} answer assertions")
        combined_smt = self.combine_smt(policy_smt, analysis_result.smt_assertions)
        
        # Log the full combined SMT code
        logger.info("========== 完整SMT-LIB代码（传入Z3求解器） ==========")
        for line in combined_smt.split('\n'):
            if line.strip():
                logger.info(f"  {line}")
        
        # Configure solver options
        solver_options = SolverOptions(
            timeout_ms=options.timeout_ms,
            produce_unsat_cores=True,
            produce_models=True,
        )
        
        # Call the solver
        logger.info(f"========== 调用Z3求解器 (timeout={options.timeout_ms}ms) ==========")
        solver_result = await self._solver.check_sat(combined_smt, solver_options)
        
        # Log the full solver response
        logger.info(f"========== Z3求解器响应 ==========")
        logger.info(f"  结果类型: {solver_result.type.value}")
        if solver_result.model:
            logger.info(f"  模型(Model):")
            for line in solver_result.model.split('\n'):
                if line.strip():
                    logger.info(f"    {line}")
        if solver_result.unsat_core:
            logger.info(f"  UNSAT Core: {solver_result.unsat_core}")
        if solver_result.reason:
            logger.info(f"  原因: {solver_result.reason}")
        
        # Interpret the result
        status, violated_rules, hallucinations, explanation = self.interpret_result(
            solver_result=solver_result,
            rules=rules,
            assignments=analysis_result.assignments,
            confidence=analysis_result.overall_confidence,
            confidence_threshold=options.confidence_threshold,
        )
        
        # Generate findings
        findings = self.generate_findings(
            assignments=analysis_result.assignments,
            solver_result=solver_result,
            rules=rules,
            status=status,
        )
        
        execution_time_ms = int((time.time() - start_time) * 1000)
        
        logger.info(f"Validation completed: policy_id={policy_id}, status={status.value}, findings={len(findings)}, violated_rules={len(violated_rules)}, time={execution_time_ms}ms")
        
        # Build debug info if requested
        debug_info = None
        if options.include_debug_info:
            debug_info = DebugInfo(
                smt_input=combined_smt,
                smt_output=str(solver_result),
                solver_version=self._solver.get_version(),
            )
        
        return ValidationResult(
            status=status,
            policy_id=policy_id,
            original_answer=original_answer,
            confidence_threshold=options.confidence_threshold,
            findings=findings,
            violated_rules=violated_rules,
            hallucinated_statements=hallucinations,
            explanation=explanation,
            execution_time_ms=execution_time_ms,
            timestamp=datetime.now(),
            debug_info=debug_info,
        )

    def validate_sync(
        self,
        policy_id: str,
        policy_smt: SMTCode,
        rules: List[Rule],
        analysis_result: AnalysisResult,
        original_answer: str,
        options: Optional[ValidationOptions] = None,
    ) -> ValidationResult:
        """
        Synchronous version of validate for non-async contexts.
        
        Args:
            policy_id: ID of the policy being validated against.
            policy_smt: SMT-LIB code from the policy.
            rules: List of policy rules.
            analysis_result: Result from answer analysis.
            original_answer: The original LLM answer text.
            options: Optional validation options.
            
        Returns:
            ValidationResult with complete validation details.
        """
        if options is None:
            options = ValidationOptions()
        
        start_time = time.time()
        
        # Handle case with no translations
        if not analysis_result.assignments:
            execution_time_ms = int((time.time() - start_time) * 1000)
            return ValidationResult(
                status=ValidationStatus.NO_TRANSLATIONS,
                policy_id=policy_id,
                original_answer=original_answer,
                confidence_threshold=options.confidence_threshold,
                findings=[],
                violated_rules=[],
                hallucinated_statements=[],
                explanation="No variable assignments could be extracted from the answer. "
                           "The answer may be unrelated to the policy.",
                execution_time_ms=execution_time_ms,
                timestamp=datetime.now(),
                debug_info=None,
            )
        
        # Combine policy SMT with answer assertions
        combined_smt = self.combine_smt(policy_smt, analysis_result.smt_assertions)
        
        # Configure solver options
        solver_options = SolverOptions(
            timeout_ms=options.timeout_ms,
            produce_unsat_cores=True,
            produce_models=True,
        )
        
        # Call the solver synchronously
        solver_result = self._solver.check_sat_sync(combined_smt, solver_options)
        
        # Interpret the result
        status, violated_rules, hallucinations, explanation = self.interpret_result(
            solver_result=solver_result,
            rules=rules,
            assignments=analysis_result.assignments,
            confidence=analysis_result.overall_confidence,
            confidence_threshold=options.confidence_threshold,
        )
        
        # Generate findings
        findings = self.generate_findings(
            assignments=analysis_result.assignments,
            solver_result=solver_result,
            rules=rules,
            status=status,
        )
        
        execution_time_ms = int((time.time() - start_time) * 1000)
        
        # Build debug info if requested
        debug_info = None
        if options.include_debug_info:
            debug_info = DebugInfo(
                smt_input=combined_smt,
                smt_output=str(solver_result),
                solver_version=self._solver.get_version(),
            )
        
        return ValidationResult(
            status=status,
            policy_id=policy_id,
            original_answer=original_answer,
            confidence_threshold=options.confidence_threshold,
            findings=findings,
            violated_rules=violated_rules,
            hallucinated_statements=hallucinations,
            explanation=explanation,
            execution_time_ms=execution_time_ms,
            timestamp=datetime.now(),
            debug_info=debug_info,
        )
