# Core module - 核心组件
"""
Core components including:
- DocumentParser: Document parsing
- RuleExtractor: Rule extraction
- VariableExtractor: Variable extraction
- SMTConverter: SMT-LIB conversion
- AnswerAnalyzer: Answer analysis
- ValidationEngine: Validation engine
- Z3Solver: Z3 solver adapter
"""

from src.core.document_parser import DocumentParseError, DocumentParser
from src.core.rule_extractor import RuleExtractor
from src.core.variable_extractor import VariableExtractor
from src.core.smt_converter import SMTConverter
from src.core.answer_analyzer import AnswerAnalyzer, AnswerAnalyzerError
from src.core.z3_solver import Z3Solver, Z3SolverError
from src.core.validation_engine import ValidationEngine, ValidationEngineError
from src.core.models import (
    # Enums
    VariableType,
    ValidationStatus,
    FindingType,
    ComparisonOperator,
    RuleType,
    SolverResultType,
    # Document models
    SourceLocation,
    DocumentMetadata,
    DocumentSection,
    ParsedDocument,
    # Variable models
    EnumOption,
    Variable,
    VariableAssignment,
    # Rule models
    Condition,
    Conclusion,
    Rule,
    ExtractionWarning,
    RuleExtractionResult,
    VariableExtractionResult,
    # SMT models
    SMTCode,
    SolverResult,
    SolverOptions,
    # Validation models
    Assignment,
    SupportingRule,
    Finding,
    ViolatedRule,
    HallucinatedStatement,
    DebugInfo,
    ValidationResult,
    ValidationOptions,
    # Analysis models
    AnalysisResult,
    # Policy models
    PolicyDocument,
    Policy,
    StoredRule,
    StoredVariable,
    # Test models
    TestCase,
    TestDebugInfo,
    TestResult,
    TestSuiteResult,
    # Batch models
    BatchValidationOptions,
    BatchSummary,
    BatchValidationResult,
    # Request/Response models
    CreatePolicyRequest,
    AddDocumentRequest,
    ValidateRequest,
    BatchValidateRequest,
)

__all__ = [
    # Document parser
    "DocumentParser",
    "DocumentParseError",
    # Extractors
    "RuleExtractor",
    "VariableExtractor",
    # SMT Converter
    "SMTConverter",
    # Answer Analyzer
    "AnswerAnalyzer",
    "AnswerAnalyzerError",
    # Z3 Solver
    "Z3Solver",
    "Z3SolverError",
    # Validation Engine
    "ValidationEngine",
    "ValidationEngineError",
    # Enums
    "VariableType",
    "ValidationStatus",
    "FindingType",
    "ComparisonOperator",
    "RuleType",
    "SolverResultType",
    # Document models
    "SourceLocation",
    "DocumentMetadata",
    "DocumentSection",
    "ParsedDocument",
    # Variable models
    "EnumOption",
    "Variable",
    "VariableAssignment",
    # Rule models
    "Condition",
    "Conclusion",
    "Rule",
    "ExtractionWarning",
    "RuleExtractionResult",
    "VariableExtractionResult",
    # SMT models
    "SMTCode",
    "SolverResult",
    "SolverOptions",
    # Validation models
    "Assignment",
    "SupportingRule",
    "Finding",
    "ViolatedRule",
    "HallucinatedStatement",
    "DebugInfo",
    "ValidationResult",
    "ValidationOptions",
    # Analysis models
    "AnalysisResult",
    # Policy models
    "PolicyDocument",
    "Policy",
    "StoredRule",
    "StoredVariable",
    # Test models
    "TestCase",
    "TestDebugInfo",
    "TestResult",
    "TestSuiteResult",
    # Batch models
    "BatchValidationOptions",
    "BatchSummary",
    "BatchValidationResult",
    # Request/Response models
    "CreatePolicyRequest",
    "AddDocumentRequest",
    "ValidateRequest",
    "BatchValidateRequest",
]
