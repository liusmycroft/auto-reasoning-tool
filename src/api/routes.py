"""
REST API Routes for SMT Guardrails.

This module implements all REST API endpoints for:
- Policy Management (CRUD operations)
- Validation (single and batch)
- Test Management (CRUD and execution)

All endpoints are async and use Pydantic models for request/response validation.
"""

from typing import List, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from src.core.models import (
    BatchSummary,
    BatchValidationOptions,
    Finding,
    Policy,
    StoredRule,
    StoredVariable,
    TestCase,
    TestDebugInfo,
    TestResult,
    TestSuiteResult,
    ValidationOptions,
    ValidationResult,
    ValidationStatus,
)
from src.services.policy_service import PolicyService, PolicyServiceError
from src.services.test_service import TestService, TestServiceError
from src.services.validation_service import ValidationService, ValidationServiceError


# ============================================================================
# Request/Response Models for API
# ============================================================================


class CreatePolicyRequestBody(BaseModel):
    """Request body for creating a policy."""
    name: str = Field(..., min_length=1, description="Policy name")
    description: Optional[str] = Field(None, description="Policy description")


class AddDocumentRequestBody(BaseModel):
    """Request body for adding a document to a policy."""
    content: str = Field(..., min_length=1, description="Document content")
    filename: str = Field(..., min_length=1, description="Document filename")
    domain: str = Field("default", description="Knowledge domain (e.g. 'hr', 'legal', 'medical', 'default')")
    extraction_mode: str = Field("regex_only", description="Extraction mode: 'regex_only', 'llm_only', 'regex_then_llm'")


class UpdateDocumentRequestBody(BaseModel):
    """Request body for updating a document."""
    content: str = Field(..., min_length=1, description="New document content")
    domain: str = Field("default", description="Knowledge domain")
    extraction_mode: str = Field("regex_only", description="Extraction mode: 'regex_only', 'llm_only', 'regex_then_llm'")


class ValidateRequestBody(BaseModel):
    """Request body for single validation."""
    policy_id: str = Field(..., description="Policy ID to validate against")
    answer: str = Field(..., min_length=1, description="LLM answer to validate")
    timeout_ms: int = Field(30000, ge=1000, description="Timeout in milliseconds")
    include_debug_info: bool = Field(False, description="Include debug information")
    confidence_threshold: float = Field(0.8, ge=0.0, le=1.0, description="Confidence threshold")


class BatchValidateRequestBody(BaseModel):
    """Request body for batch validation."""
    policy_id: str = Field(..., description="Policy ID to validate against")
    answers: List[str] = Field(..., min_items=1, description="List of LLM answers to validate")
    timeout_ms: int = Field(30000, ge=1000, description="Timeout in milliseconds")
    include_debug_info: bool = Field(False, description="Include debug information")
    confidence_threshold: float = Field(0.8, ge=0.0, le=1.0, description="Confidence threshold")
    max_concurrency: int = Field(5, ge=1, le=20, description="Maximum concurrent validations")


class BatchValidationResultResponse(BaseModel):
    """Response for batch validation."""
    results: List[ValidationResult]
    summary: BatchSummary


class CreateTestCaseRequestBody(BaseModel):
    """Request body for creating a test case."""
    name: str = Field(..., min_length=1, description="Test case name")
    query: str = Field(..., description="User question")
    content: str = Field(..., min_length=1, description="LLM answer to test")
    expected_status: ValidationStatus = Field(..., description="Expected validation status")
    confidence_threshold: float = Field(0.8, ge=0.0, le=1.0, description="Confidence threshold")
    description: Optional[str] = Field(None, description="Test case description")


class ErrorResponse(BaseModel):
    """Standard error response."""
    error_code: str
    message: str
    detail: Optional[str] = None


# ============================================================================
# Router Setup
# ============================================================================

# Create routers for different API groups
policy_router = APIRouter(prefix="/policies", tags=["Policies"])
validation_router = APIRouter(prefix="/validate", tags=["Validation"])

# Service instances (will be set by dependency injection in main.py)
_policy_service: Optional[PolicyService] = None
_validation_service: Optional[ValidationService] = None
_test_service: Optional[TestService] = None


def get_policy_service() -> PolicyService:
    """Get the policy service instance."""
    if _policy_service is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Policy service not initialized",
        )
    return _policy_service


def get_validation_service() -> ValidationService:
    """Get the validation service instance."""
    if _validation_service is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Validation service not initialized",
        )
    return _validation_service


def get_test_service() -> TestService:
    """Get the test service instance."""
    if _test_service is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Test service not initialized",
        )
    return _test_service


def set_services(
    policy_service: PolicyService,
    validation_service: ValidationService,
    test_service: TestService,
) -> None:
    """Set the service instances for dependency injection."""
    global _policy_service, _validation_service, _test_service
    _policy_service = policy_service
    _validation_service = validation_service
    _test_service = test_service


# ============================================================================
# Policy Management Endpoints
# ============================================================================


@policy_router.get(
    "/domains",
    summary="List available knowledge domains",
)
async def list_domains():
    """
    List all available knowledge domain configurations.

    Returns a list of domains that can be used when adding documents.
    """
    service = get_policy_service()
    return service.get_available_domains()


@policy_router.post(
    "",
    response_model=Policy,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new policy",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request"},
    },
)
async def create_policy(request: CreatePolicyRequestBody) -> Policy:
    """
    Create a new automated reasoning policy.
    
    - **name**: Policy name (required)
    - **description**: Optional policy description
    
    Returns the created policy with a unique ID.
    """
    from src.core.models import CreatePolicyRequest
    
    service = get_policy_service()
    try:
        policy = await service.create_policy(
            CreatePolicyRequest(name=request.name, description=request.description)
        )
        return policy
    except PolicyServiceError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.get(
    "",
    response_model=List[Policy],
    summary="List all policies",
)
async def list_policies() -> List[Policy]:
    """
    List all automated reasoning policies.
    
    Returns a list of all policies with their basic information.
    """
    service = get_policy_service()
    return await service.list_policies()


@policy_router.get(
    "/{policy_id}",
    response_model=Policy,
    summary="Get a policy by ID",
    responses={
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def get_policy(policy_id: str) -> Policy:
    """
    Get a specific policy by its ID.
    
    - **policy_id**: The unique policy identifier
    
    Returns the policy details including documents.
    """
    service = get_policy_service()
    try:
        return await service.get_policy(policy_id)
    except PolicyServiceError as e:
        if e.error_code == "POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.delete(
    "/{policy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a policy",
    responses={
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def delete_policy(policy_id: str) -> None:
    """
    Delete a policy and all its associated data.
    
    - **policy_id**: The unique policy identifier
    
    This will cascade delete all documents, rules, variables, and test cases.
    """
    service = get_policy_service()
    try:
        await service.delete_policy(policy_id)
    except PolicyServiceError as e:
        if e.error_code == "POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


# ============================================================================
# Document Management Endpoints
# ============================================================================


@policy_router.post(
    "/{policy_id}/documents",
    response_model=Policy,
    status_code=status.HTTP_201_CREATED,
    summary="Add a document to a policy",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request or parse error"},
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def add_document(policy_id: str, request: AddDocumentRequestBody) -> Policy:
    """
    Add a document to a policy.
    
    The document will be parsed and rules/variables will be extracted automatically.
    
    - **policy_id**: The policy to add the document to
    - **content**: Document content (txt or markdown)
    - **filename**: Document filename (determines format)
    
    Returns the updated policy.
    """
    from src.core.models import AddDocumentRequest
    
    service = get_policy_service()
    try:
        policy = await service.add_document(
            AddDocumentRequest(
                policy_id=policy_id,
                content=request.content,
                filename=request.filename,
                domain=request.domain,
                extraction_mode=request.extraction_mode,
            )
        )
        return policy
    except PolicyServiceError as e:
        if e.error_code == "POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.put(
    "/{policy_id}/documents/{document_id}",
    response_model=Policy,
    summary="Update a document",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request or parse error"},
        404: {"model": ErrorResponse, "description": "Policy or document not found"},
    },
)
async def update_document(
    policy_id: str,
    document_id: str,
    request: UpdateDocumentRequestBody,
) -> Policy:
    """
    Update a document in a policy.
    
    The document will be re-parsed and rules/variables will be updated.
    
    - **policy_id**: The policy containing the document
    - **document_id**: The document to update
    - **content**: New document content
    
    Returns the updated policy.
    """
    service = get_policy_service()
    try:
        policy = await service.update_document(
            policy_id=policy_id,
            document_id=document_id,
            content=request.content,
            domain=request.domain,
            extraction_mode=request.extraction_mode,
        )
        return policy
    except PolicyServiceError as e:
        if e.error_code in ("POLICY_NOT_FOUND", "POLICY_DOC_NOT_FOUND"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.delete(
    "/{policy_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document from a policy",
    responses={
        404: {"model": ErrorResponse, "description": "Policy or document not found"},
    },
)
async def delete_document(policy_id: str, document_id: str) -> None:
    """
    Delete a document from a policy.
    
    This will also delete all rules and variables extracted from this document.
    
    - **policy_id**: The policy containing the document
    - **document_id**: The document to delete
    """
    service = get_policy_service()
    try:
        # First verify policy exists
        policy = await service.get_policy(policy_id)
        
        # Find and delete the document
        document_found = False
        for doc in policy.documents:
            if doc.id == document_id:
                document_found = True
                break
        
        if not document_found:
            raise PolicyServiceError(
                f"Document not found: {document_id}",
                "POLICY_DOC_NOT_FOUND",
            )
        
        # Delete document through policy store
        await service.policy_store.delete_document(policy_id, document_id)
        
    except PolicyServiceError as e:
        if e.error_code in ("POLICY_NOT_FOUND", "POLICY_DOC_NOT_FOUND"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


# ============================================================================
# Validation Endpoints
# ============================================================================


@validation_router.post(
    "",
    response_model=ValidationResult,
    summary="Validate a single answer",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request"},
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def validate_answer(request: ValidateRequestBody) -> ValidationResult:
    """
    Validate a single LLM answer against policy rules.
    
    - **policy_id**: The policy to validate against
    - **answer**: The LLM answer to validate
    - **timeout_ms**: Validation timeout in milliseconds (default: 30000)
    - **include_debug_info**: Include SMT debug information (default: false)
    - **confidence_threshold**: Confidence threshold for translation (default: 0.8)
    
    Returns the validation result with status and findings.
    """
    from src.core.models import ValidateRequest
    
    service = get_validation_service()
    try:
        result = await service.validate(
            ValidateRequest(
                policy_id=request.policy_id,
                answer=request.answer,
                options=ValidationOptions(
                    timeout_ms=request.timeout_ms,
                    include_debug_info=request.include_debug_info,
                    confidence_threshold=request.confidence_threshold,
                ),
            )
        )
        return result
    except ValidationServiceError as e:
        if e.error_code == "VAL_POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@validation_router.post(
    "/batch",
    response_model=BatchValidationResultResponse,
    summary="Batch validate multiple answers",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request"},
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def batch_validate(request: BatchValidateRequestBody) -> BatchValidationResultResponse:
    """
    Validate multiple LLM answers in batch with concurrency control.
    
    - **policy_id**: The policy to validate against
    - **answers**: List of LLM answers to validate
    - **timeout_ms**: Validation timeout per answer in milliseconds (default: 30000)
    - **include_debug_info**: Include SMT debug information (default: false)
    - **confidence_threshold**: Confidence threshold for translation (default: 0.8)
    - **max_concurrency**: Maximum concurrent validations (default: 5)
    
    Returns all validation results with a summary.
    """
    from src.core.models import BatchValidateRequest
    
    service = get_validation_service()
    try:
        result = await service.batch_validate(
            BatchValidateRequest(
                policy_id=request.policy_id,
                answers=request.answers,
                options=BatchValidationOptions(
                    timeout_ms=request.timeout_ms,
                    include_debug_info=request.include_debug_info,
                    confidence_threshold=request.confidence_threshold,
                    max_concurrency=request.max_concurrency,
                ),
            )
        )
        return BatchValidationResultResponse(
            results=result.results,
            summary=result.summary,
        )
    except ValidationServiceError as e:
        if e.error_code == "VAL_POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


# ============================================================================
# Test Management Endpoints
# ============================================================================


@policy_router.post(
    "/{policy_id}/tests",
    response_model=TestCase,
    status_code=status.HTTP_201_CREATED,
    summary="Create a test case",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request"},
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def create_test_case(
    policy_id: str,
    request: CreateTestCaseRequestBody,
) -> TestCase:
    """
    Create a new test case for a policy.
    
    - **policy_id**: The policy to create the test case for
    - **name**: Test case name
    - **query**: User question (input)
    - **content**: LLM answer to test
    - **expected_status**: Expected validation status (VALID/INVALID/etc.)
    - **confidence_threshold**: Confidence threshold for validation
    - **description**: Optional test case description
    
    Returns the created test case.
    """
    service = get_test_service()
    try:
        test_case = await service.create_test_case(
            policy_id=policy_id,
            name=request.name,
            query=request.query,
            content=request.content,
            expected_status=request.expected_status,
            confidence_threshold=request.confidence_threshold,
            description=request.description,
        )
        return test_case
    except TestServiceError as e:
        if e.error_code == "TEST_POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.get(
    "/{policy_id}/tests",
    response_model=List[TestCase],
    summary="List test cases for a policy",
)
async def list_test_cases(policy_id: str) -> List[TestCase]:
    """
    List all test cases for a policy.
    
    - **policy_id**: The policy to list test cases for
    
    Returns a list of test cases.
    """
    service = get_test_service()
    return await service.get_test_cases(policy_id)


@policy_router.post(
    "/{policy_id}/tests/{test_id}/run",
    response_model=TestResult,
    summary="Run a single test case",
    responses={
        404: {"model": ErrorResponse, "description": "Test case not found"},
        500: {"model": ErrorResponse, "description": "Test execution error"},
    },
)
async def run_test(policy_id: str, test_id: str) -> TestResult:
    """
    Run a single test case.
    
    - **policy_id**: The policy containing the test case
    - **test_id**: The test case to run
    
    Returns the test result with pass/fail status and details.
    """
    service = get_test_service()
    try:
        result = await service.run_test(test_id)
        return result
    except TestServiceError as e:
        if e.error_code == "TEST_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        if e.error_code == "TEST_EXECUTION_ERROR":
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.post(
    "/{policy_id}/tests/run",
    response_model=TestSuiteResult,
    summary="Run all test cases for a policy",
)
async def run_all_tests(policy_id: str) -> TestSuiteResult:
    """
    Run all test cases for a policy.
    
    - **policy_id**: The policy to run tests for
    
    Returns the test suite result with summary and individual results.
    """
    service = get_test_service()
    result = await service.run_all_tests(policy_id)
    return result


@policy_router.delete(
    "/{policy_id}/tests/{test_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a test case",
    responses={
        404: {"model": ErrorResponse, "description": "Test case not found"},
    },
)
async def delete_test_case(policy_id: str, test_id: str) -> None:
    """
    Delete a test case.
    
    - **policy_id**: The policy containing the test case
    - **test_id**: The test case to delete
    """
    service = get_test_service()
    try:
        await service.delete_test_case(test_id)
    except TestServiceError as e:
        if e.error_code == "TEST_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


# ============================================================================
# Additional Policy Endpoints (Rules and Variables)
# ============================================================================


@policy_router.get(
    "/{policy_id}/rules",
    response_model=List[StoredRule],
    summary="Get policy rules",
    responses={
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def get_policy_rules(policy_id: str) -> List[StoredRule]:
    """
    Get all rules for a policy.
    
    - **policy_id**: The policy to get rules for
    
    Returns a list of stored rules with their SMT code.
    """
    service = get_policy_service()
    try:
        return await service.get_policy_rules(policy_id)
    except PolicyServiceError as e:
        if e.error_code == "POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )


@policy_router.get(
    "/{policy_id}/variables",
    response_model=List[StoredVariable],
    summary="Get policy variables",
    responses={
        404: {"model": ErrorResponse, "description": "Policy not found"},
    },
)
async def get_policy_variables(policy_id: str) -> List[StoredVariable]:
    """
    Get all variables for a policy.
    
    - **policy_id**: The policy to get variables for
    
    Returns a list of stored variables with their SMT code.
    """
    service = get_policy_service()
    try:
        return await service.get_policy_variables(policy_id)
    except PolicyServiceError as e:
        if e.error_code == "POLICY_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": e.error_code, "message": e.message},
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": e.error_code, "message": e.message},
        )
