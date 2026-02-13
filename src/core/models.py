"""
Core data models for SMT Guardrails.

This module defines all Pydantic models used throughout the system,
including enums, base models, and complex data structures.
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional, Union

from pydantic import BaseModel, Field


# ============================================================================
# Enums
# ============================================================================


class VariableType(str, Enum):
    """Variable types supported by the system."""

    BOOL = "BOOL"  # Boolean: true or false
    INT = "INT"  # Integer: positive or negative integers
    NUMBER = "NUMBER"  # Number: decimal precision positive or negative numbers
    ENUM = "ENUM"  # Enum: user-defined fixed set of options


class ValidationStatus(str, Enum):
    """Validation result status types based on AWS Bedrock Guardrails."""

    VALID = "VALID"  # Statement consistent with policy rules, mathematically provable
    INVALID = "INVALID"  # Statement contradicts policy rules, mathematically provable
    SATISFIABLE = "SATISFIABLE"  # Statement satisfies some rule interpretations
    IMPOSSIBLE = "IMPOSSIBLE"  # Cannot translate, premise or policy conflict
    TRANSLATION_AMBIGUOUS = "TRANSLATION_AMBIGUOUS"  # Translation ambiguous, needs more context
    TOO_COMPLEX = "TOO_COMPLEX"  # Input too complex, exceeds processing time limit
    NO_TRANSLATIONS = "NO_TRANSLATIONS"  # Input unrelated to policy, cannot translate


class FindingType(str, Enum):
    """Types of findings in validation results."""

    PREMISE = "PREMISE"  # Premise: provides context, assumptions, or conditions
    CLAIM = "CLAIM"  # Claim: factual statement being evaluated for accuracy


class ComparisonOperator(str, Enum):
    """Comparison operators for rules."""

    EQ = "="
    NE = "!="
    GT = ">"
    LT = "<"
    GE = ">="
    LE = "<="


class RuleType(str, Enum):
    """Types of rules."""

    CONDITIONAL = "conditional"  # If-then rules
    UNIVERSAL = "universal"  # Universal rules (always true)
    CONSTRAINT = "constraint"  # Constraint rules


class SolverResultType(str, Enum):
    """SMT solver result types."""

    SAT = "sat"
    UNSAT = "unsat"
    UNKNOWN = "unknown"


# ============================================================================
# Source Location
# ============================================================================


class SourceLocation(BaseModel):
    """Location of content in source document."""

    document_id: str
    section_index: int = 0
    line_number: int = 0


# ============================================================================
# Document Models
# ============================================================================


class DocumentMetadata(BaseModel):
    """Metadata for parsed documents."""

    size: int
    uploaded_at: datetime = Field(default_factory=datetime.now)
    checksum: str


class DocumentSection(BaseModel):
    """A section within a parsed document."""

    title: str = ""
    content: str
    level: int = 0  # Markdown heading level, 0 for txt


class ParsedDocument(BaseModel):
    """Result of document parsing."""

    id: str
    filename: str
    format: str  # 'txt' or 'markdown'
    content: str
    sections: List[DocumentSection] = Field(default_factory=list)
    metadata: DocumentMetadata


# ============================================================================
# Variable Models
# ============================================================================


class EnumOption(BaseModel):
    """An option for enum type variables."""

    value: str
    description: Optional[str] = None


class Variable(BaseModel):
    """Variable definition extracted from documents."""

    id: str
    name: str  # Variable name, e.g., "employee_age"
    type: VariableType
    description: str  # Variable description for natural language translation
    enum_options: Optional[List[EnumOption]] = None  # Options for ENUM type
    source_text: str  # Original text
    source_location: SourceLocation
    translation_hints: Optional[List[str]] = None  # Hints for translation


class VariableAssignment(BaseModel):
    """Assignment of a value to a variable during validation."""

    variable_id: str
    variable_name: str
    value: Union[str, int, float, bool]
    confidence: float = Field(ge=0.0, le=1.0)  # Translation confidence (0.0 - 1.0)
    source_text: str  # Source text
    explanation: str  # Assignment explanation


# ============================================================================
# Rule Models
# ============================================================================


class Condition(BaseModel):
    """Condition part of a rule."""

    subject: str
    predicate: str
    object: Union[str, int, float, bool]
    operator: ComparisonOperator = ComparisonOperator.EQ


class Conclusion(BaseModel):
    """Conclusion part of a rule."""

    subject: str
    predicate: str
    object: Union[str, int, float, bool]
    operator: Optional[ComparisonOperator] = None


class Rule(BaseModel):
    """Rule extracted from documents."""

    id: str
    type: RuleType
    condition: Optional[Condition] = None  # Condition part
    conclusion: Conclusion  # Conclusion part
    source_text: str  # Original text
    source_location: SourceLocation
    referenced_variables: List[str] = Field(default_factory=list)  # Referenced variable names


class ExtractionWarning(BaseModel):
    """Warning generated during extraction."""

    message: str
    location: SourceLocation
    original_text: str


class RuleExtractionResult(BaseModel):
    """Result of rule extraction."""

    rules: List[Rule] = Field(default_factory=list)
    warnings: List[ExtractionWarning] = Field(default_factory=list)


class VariableExtractionResult(BaseModel):
    """Result of variable extraction."""

    variables: List[Variable] = Field(default_factory=list)
    warnings: List[ExtractionWarning] = Field(default_factory=list)


# ============================================================================
# SMT Models
# ============================================================================


class SMTCode(BaseModel):
    """SMT-LIB code representation."""

    declarations: List[str] = Field(default_factory=list)  # Sort and function declarations
    assertions: List[str] = Field(default_factory=list)  # Assertions
    full_code: str = ""  # Complete SMT-LIB code


class SolverResult(BaseModel):
    """Result from SMT solver."""

    type: SolverResultType
    model: Optional[str] = None  # Model when SAT
    unsat_core: Optional[List[str]] = None  # Core when UNSAT
    reason: Optional[str] = None  # Reason when UNKNOWN


class SolverOptions(BaseModel):
    """Options for SMT solver."""

    timeout_ms: int = 30000
    produce_unsat_cores: bool = True
    produce_models: bool = True


# ============================================================================
# Validation Models
# ============================================================================


class Assignment(BaseModel):
    """Variable assignment for proving findings."""

    variable: str
    value: Union[str, int, float, bool]
    explanation: str


class SupportingRule(BaseModel):
    """Rule supporting a finding."""

    rule_id: str
    rule_text: str
    relevance: str  # Explanation of rule relevance to finding


class Finding(BaseModel):
    """A finding in validation results - factual statement from test question/answer."""

    id: str
    type: FindingType
    text: str  # Original text
    result: ValidationStatus  # Validation result for this finding
    confidence: float = Field(ge=0.0, le=1.0)  # Translation confidence
    assignments: List[Assignment] = Field(default_factory=list)  # Variable assignments
    supporting_rules: List[SupportingRule] = Field(default_factory=list)  # Supporting rules
    logic_statement: Optional[str] = None  # Converted formal logic statement


class ViolatedRule(BaseModel):
    """A rule that was violated."""

    rule_id: str
    rule_text: str
    explanation: str
    grounding_source: str


class HallucinatedStatement(BaseModel):
    """A statement identified as hallucination."""

    statement_text: str
    reason: str
    related_grounding_source: Optional[str] = None


class DebugInfo(BaseModel):
    """Debug information for validation."""

    smt_input: str
    smt_output: str
    solver_version: str


class ValidationResult(BaseModel):
    """Complete validation result."""

    status: ValidationStatus
    policy_id: str
    original_answer: str
    confidence_threshold: float = 0.8
    findings: List[Finding] = Field(default_factory=list)
    violated_rules: List[ViolatedRule] = Field(default_factory=list)
    hallucinated_statements: List[HallucinatedStatement] = Field(default_factory=list)
    explanation: str
    execution_time_ms: int
    timestamp: datetime = Field(default_factory=datetime.now)
    debug_info: Optional[DebugInfo] = None


class ValidationOptions(BaseModel):
    """Options for validation."""

    timeout_ms: int = 30000
    include_debug_info: bool = False
    confidence_threshold: float = 0.8


# ============================================================================
# Analysis Models
# ============================================================================


class AnalysisResult(BaseModel):
    """Result of answer analysis."""

    assignments: List[VariableAssignment] = Field(default_factory=list)
    smt_assertions: List[str] = Field(default_factory=list)
    unrecognized_parts: List[str] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0, default=0.0)


# ============================================================================
# Policy Models
# ============================================================================


class PolicyDocument(BaseModel):
    """A document attached to a policy."""

    id: str
    filename: str
    format: str  # 'txt' or 'markdown'
    content: str
    checksum: str
    uploaded_at: datetime = Field(default_factory=datetime.now)


class Policy(BaseModel):
    """An automated reasoning policy."""

    id: str
    name: str
    description: str = ""
    documents: List[PolicyDocument] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class StoredRule(BaseModel):
    """A rule stored in the policy store."""

    id: str
    policy_id: str
    document_id: str
    rule: Rule
    smt_code: str
    created_at: datetime = Field(default_factory=datetime.now)


class StoredVariable(BaseModel):
    """A variable stored in the policy store."""

    id: str
    policy_id: str
    document_id: str
    variable: Variable
    smt_code: str
    created_at: datetime = Field(default_factory=datetime.now)


# ============================================================================
# Test Models
# ============================================================================


class TestCase(BaseModel):
    """A test case for policy validation."""

    id: str
    policy_id: str
    name: str
    query: str  # User question
    content: str  # Possible response (LLM answer)
    expected_status: ValidationStatus
    confidence_threshold: float = 0.8
    description: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)


class TestDebugInfo(BaseModel):
    """Debug information for test results."""

    translation_details: str
    rule_matches: List[str] = Field(default_factory=list)
    possible_causes: List[str] = Field(default_factory=list)


class TestResult(BaseModel):
    """Result of running a test case."""

    test_case_id: str
    passed: bool  # Whether expected matches actual
    expected_status: ValidationStatus
    actual_status: ValidationStatus
    validation_result: ValidationResult
    findings: List[Finding] = Field(default_factory=list)
    diff_explanation: Optional[str] = None  # Explanation when test fails
    debug_info: Optional[TestDebugInfo] = None


class TestSuiteResult(BaseModel):
    """Result of running all tests for a policy."""

    policy_id: str
    total_tests: int
    passed: int
    failed: int
    results: List[TestResult] = Field(default_factory=list)
    execution_time_ms: int


# ============================================================================
# Batch Validation Models
# ============================================================================


class BatchValidationOptions(ValidationOptions):
    """Options for batch validation."""

    max_concurrency: int = 5


class BatchSummary(BaseModel):
    """Summary of batch validation results."""

    total: int
    valid: int
    invalid: int
    unknown: int
    failed: int
    total_time_ms: int


class BatchValidationResult(BaseModel):
    """Result of batch validation."""

    results: List[ValidationResult] = Field(default_factory=list)
    summary: BatchSummary


# ============================================================================
# Request/Response Models
# ============================================================================


class CreatePolicyRequest(BaseModel):
    """Request to create a policy."""

    name: str
    description: Optional[str] = None


class AddDocumentRequest(BaseModel):
    """Request to add a document to a policy."""

    policy_id: str
    content: str
    filename: str
    domain: str = "default"  # Domain config to use (e.g. 'hr', 'legal', 'medical', 'default')
    extraction_mode: str = "regex_only"  # 'regex_only', 'llm_only', 'regex_then_llm'


class ValidateRequest(BaseModel):
    """Request to validate an answer."""

    policy_id: str
    answer: str
    options: Optional[ValidationOptions] = None


class BatchValidateRequest(BaseModel):
    """Request for batch validation."""

    policy_id: str
    answers: List[str]
    options: Optional[BatchValidationOptions] = None
