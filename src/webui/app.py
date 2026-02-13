"""
SMT Guardrails Web UI Backend.

This module provides a FastAPI backend for the Vue.js frontend:
- Policy management (create, list, delete)
- Document management (add, update, delete)
- Validation (single and batch)
- Test case management and execution
- System logs viewer with real-time updates
- Rules and variables viewer
"""

import asyncio
import logging
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from src.core.logging_config import set_correlation_id, clear_correlation_id
from src.core.models import (
    AddDocumentRequest,
    BatchValidateRequest,
    BatchValidationOptions,
    CreatePolicyRequest,
    ValidateRequest,
    ValidationOptions,
    ValidationStatus,
)
from src.services.policy_service import PolicyService, PolicyServiceError
from src.services.test_service import TestService, TestServiceError
from src.services.validation_service import ValidationService, ValidationServiceError
from src.storage.policy_store import PolicyStore
from src.storage.test_case_store import TestCaseStore
from src.webui.seed_data import generate_seed_data


# =============================================================================
# Logging Handler for UI
# =============================================================================


class UILogHandler(logging.Handler):
    """Custom logging handler that stores logs for UI display."""
    
    def __init__(self, max_logs: int = 2000):
        super().__init__()
        self.logs: deque = deque(maxlen=max_logs)
        self.setFormatter(logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        ))
    
    def emit(self, record):
        try:
            msg = self.format(record)
            self.logs.append({
                'timestamp': datetime.now().isoformat(),
                'level': record.levelname,
                'logger': record.name,
                'message': record.getMessage(),
                'formatted': msg,
            })
        except Exception:
            self.handleError(record)
    
    def get_logs(self, level_filter: str = "ALL", logger_filter: str = "", limit: int = 100) -> List[dict]:
        """Get logs with optional filtering."""
        filtered = []
        for log in reversed(list(self.logs)):
            if level_filter != "ALL" and log['level'] != level_filter:
                continue
            if logger_filter and logger_filter.lower() not in log['logger'].lower():
                continue
            filtered.append(log)
            if len(filtered) >= limit:
                break
        return filtered
    
    def get_log_stats(self) -> dict:
        """Get statistics about logged messages."""
        stats = {'DEBUG': 0, 'INFO': 0, 'WARNING': 0, 'ERROR': 0, 'CRITICAL': 0}
        for log in self.logs:
            if log['level'] in stats:
                stats[log['level']] += 1
        return stats


# Global log handler
ui_log_handler = UILogHandler()

# Configure root logger to use our handler
root_logger = logging.getLogger()
root_logger.addHandler(ui_log_handler)
root_logger.setLevel(logging.DEBUG)

# Get logger for this module
logger = logging.getLogger(__name__)


# =============================================================================
# Request/Response Models
# =============================================================================


class CreateTestCaseRequest(BaseModel):
    name: str
    query: str
    content: str
    expected_status: str
    confidence_threshold: float = 0.8
    description: Optional[str] = None


class ValidateSingleRequest(BaseModel):
    policy_id: str
    answer: str
    timeout_ms: int = 30000
    confidence_threshold: float = 0.8
    include_debug: bool = False


class ValidateBatchRequest(BaseModel):
    policy_id: str
    answers: List[str]
    timeout_ms: int = 30000
    confidence_threshold: float = 0.8
    max_concurrency: int = 5


class LogsRequest(BaseModel):
    level_filter: str = "ALL"
    logger_filter: str = ""
    limit: int = 100


# =============================================================================
# WebUI Application
# =============================================================================


def create_webui_app(
    policy_store: Optional[PolicyStore] = None,
    test_case_store: Optional[TestCaseStore] = None,
) -> FastAPI:
    """
    Create the FastAPI WebUI application.
    
    Args:
        policy_store: Optional PolicyStore instance
        test_case_store: Optional TestCaseStore instance
        
    Returns:
        FastAPI application
    """
    logger.info("Initializing WebUI application")
    
    # Initialize stores and services
    _policy_store = policy_store or PolicyStore()
    _test_case_store = test_case_store or TestCaseStore()
    
    policy_service = PolicyService(policy_store=_policy_store)
    validation_service = ValidationService(policy_store=_policy_store)
    test_service = TestService(
        test_case_store=_test_case_store,
        validation_service=validation_service,
    )
    
    logger.info("Services initialized successfully")
    
    app = FastAPI(
        title="SMT Guardrails WebUI",
        description="Web UI backend for SMT Guardrails system",
        version="1.0.0",
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Startup event: generate seed data
    @app.on_event("startup")
    async def on_startup():
        try:
            await generate_seed_data(policy_service, test_service)
        except Exception as e:
            logger.error(f"Seed data generation failed: {e}", exc_info=True)
    
    # ==========================================================================
    # Policy Management Endpoints
    # ==========================================================================

    @app.get("/api/webui/domains")
    async def list_domains():
        """List available knowledge domain configurations."""
        return {"success": True, "data": policy_service.get_available_domains()}

    @app.get("/api/webui/policies")
    async def list_policies():
        """List all policies."""
        logger.info("WebUI: Listing all policies")
        try:
            policies = await policy_service.list_policies()
            logger.info(f"WebUI: Found {len(policies)} policies")
            return {
                "success": True,
                "data": [p.model_dump() for p in policies],
                "count": len(policies),
            }
        except Exception as e:
            logger.error(f"WebUI: Error listing policies: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/api/webui/policies")
    async def create_policy(request: CreatePolicyRequest):
        """Create a new policy."""
        logger.info(f"WebUI: Creating policy: name='{request.name}'")
        try:
            policy = await policy_service.create_policy(request)
            logger.info(f"WebUI: Policy created successfully: id={policy.id}")
            return {"success": True, "data": policy.model_dump()}
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error creating policy: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.delete("/api/webui/policies/{policy_id}")
    async def delete_policy(policy_id: str):
        """Delete a policy."""
        logger.info(f"WebUI: Deleting policy: id={policy_id}")
        try:
            await policy_service.delete_policy(policy_id)
            logger.info(f"WebUI: Policy deleted successfully: id={policy_id}")
            return {"success": True, "message": "Policy deleted"}
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error deleting policy: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.get("/api/webui/policies/{policy_id}")
    async def get_policy_details(policy_id: str):
        """Get policy details including rules and variables."""
        logger.info(f"WebUI: Getting policy details: id={policy_id}")
        try:
            policy = await policy_service.get_policy(policy_id)
            rules = await policy_service.get_policy_rules(policy_id)
            variables = await policy_service.get_policy_variables(policy_id)
            
            logger.info(f"WebUI: Policy details retrieved: {len(rules)} rules, {len(variables)} variables")
            
            return {
                "success": True,
                "data": {
                    "policy": policy.model_dump(),
                    "rules": [r.model_dump() for r in rules],
                    "variables": [v.model_dump() for v in variables],
                }
            }
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error getting policy details: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    # ==========================================================================
    # Document Management Endpoints
    # ==========================================================================
    
    @app.post("/api/webui/policies/{policy_id}/documents")
    async def add_document(policy_id: str, request: AddDocumentRequest):
        """Add a document to a policy."""
        logger.info(f"WebUI: Adding document: policy_id={policy_id}, filename={request.filename}")
        try:
            request.policy_id = policy_id
            policy = await policy_service.add_document(request)
            rules = await policy_service.get_policy_rules(policy_id)
            variables = await policy_service.get_policy_variables(policy_id)
            
            logger.info(f"WebUI: Document added: {len(policy.documents)} docs, {len(rules)} rules, {len(variables)} vars")
            
            return {
                "success": True,
                "data": {
                    "policy": policy.model_dump(),
                    "rules_count": len(rules),
                    "variables_count": len(variables),
                }
            }
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error adding document: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.put("/api/webui/policies/{policy_id}/documents/{document_id}")
    async def update_document(policy_id: str, document_id: str, content: str):
        """Update a document."""
        logger.info(f"WebUI: Updating document: policy_id={policy_id}, document_id={document_id}")
        try:
            policy = await policy_service.update_document(policy_id, document_id, content)
            logger.info("WebUI: Document updated successfully")
            return {"success": True, "data": policy.model_dump()}
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error updating document: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    # ==========================================================================
    # Validation Endpoints
    # ==========================================================================
    
    @app.post("/api/webui/validate")
    async def validate_single(request: ValidateSingleRequest):
        """Validate a single answer."""
        logger.info(f"WebUI: Validating: policy_id={request.policy_id}, answer_len={len(request.answer)}")
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting validation with correlation_id={correlation_id}")
            
            validate_request = ValidateRequest(
                policy_id=request.policy_id,
                answer=request.answer,
                options=ValidationOptions(
                    timeout_ms=request.timeout_ms,
                    confidence_threshold=request.confidence_threshold,
                    include_debug_info=request.include_debug,
                ),
            )
            result = await validation_service.validate(validate_request)
            logger.info(f"WebUI: Validation completed: status={result.status.value}")
            
            clear_correlation_id()
            return {"success": True, "data": result.model_dump()}
        except ValidationServiceError as e:
            logger.error(f"WebUI: ValidationServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error validating: {e}", exc_info=True)
            clear_correlation_id()
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/api/webui/validate/batch")
    async def validate_batch(request: ValidateBatchRequest):
        """Validate multiple answers in batch."""
        logger.info(f"WebUI: Batch validating: policy_id={request.policy_id}, count={len(request.answers)}")
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting batch validation with correlation_id={correlation_id}")
            
            batch_request = BatchValidateRequest(
                policy_id=request.policy_id,
                answers=request.answers,
                options=BatchValidationOptions(
                    timeout_ms=request.timeout_ms,
                    confidence_threshold=request.confidence_threshold,
                    max_concurrency=request.max_concurrency,
                ),
            )
            result = await validation_service.batch_validate(batch_request)
            logger.info(f"WebUI: Batch validation completed: total={result.summary.total}")
            
            clear_correlation_id()
            return {"success": True, "data": result.model_dump()}
        except ValidationServiceError as e:
            logger.error(f"WebUI: ValidationServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error batch validating: {e}", exc_info=True)
            clear_correlation_id()
            raise HTTPException(status_code=500, detail=str(e))
    
    # ==========================================================================
    # Test Management Endpoints
    # ==========================================================================
    
    @app.get("/api/webui/policies/{policy_id}/tests")
    async def list_test_cases(policy_id: str):
        """List test cases for a policy."""
        logger.info(f"WebUI: Listing test cases: policy_id={policy_id}")
        try:
            test_cases = await test_service.get_test_cases(policy_id)
            logger.info(f"WebUI: Found {len(test_cases)} test cases")
            return {
                "success": True,
                "data": [tc.model_dump() for tc in test_cases],
                "count": len(test_cases),
            }
        except Exception as e:
            logger.error(f"WebUI: Error listing test cases: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/api/webui/policies/{policy_id}/tests")
    async def create_test_case(policy_id: str, request: CreateTestCaseRequest):
        """Create a new test case."""
        logger.info(f"WebUI: Creating test case: policy_id={policy_id}, name={request.name}")
        try:
            status_map = {
                "VALID": ValidationStatus.VALID,
                "INVALID": ValidationStatus.INVALID,
                "SATISFIABLE": ValidationStatus.SATISFIABLE,
                "NO_TRANSLATIONS": ValidationStatus.NO_TRANSLATIONS,
            }
            expected = status_map.get(request.expected_status, ValidationStatus.VALID)
            
            test_case = await test_service.create_test_case(
                policy_id=policy_id,
                name=request.name,
                query=request.query,
                content=request.content,
                expected_status=expected,
                confidence_threshold=request.confidence_threshold,
                description=request.description,
            )
            logger.info(f"WebUI: Test case created: id={test_case.id}")
            return {"success": True, "data": test_case.model_dump()}
        except TestServiceError as e:
            logger.error(f"WebUI: TestServiceError: {e.error_code} - {e.message}")
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error creating test case: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.get("/api/webui/tests/{test_case_id}")
    async def get_test_case_detail(test_case_id: str):
        """Get test case details."""
        logger.info(f"WebUI: Getting test case detail: id={test_case_id}")
        try:
            test_case = await _test_case_store.get_test_case(test_case_id)
            if test_case is None:
                raise HTTPException(status_code=404, detail={"error_code": "TEST_NOT_FOUND", "message": f"Test case not found: {test_case_id}"})
            logger.info(f"WebUI: Test case detail retrieved: name='{test_case.name}'")
            return {"success": True, "data": test_case.model_dump()}
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"WebUI: Error getting test case detail: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/api/webui/tests/{test_case_id}/run")
    async def run_single_test(test_case_id: str):
        """Run a single test case."""
        logger.info(f"WebUI: Running single test: test_case_id={test_case_id}")
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting test with correlation_id={correlation_id}")
            
            result = await test_service.run_test(test_case_id)
            logger.info(f"WebUI: Test completed: passed={result.passed}")
            
            clear_correlation_id()
            return {"success": True, "data": result.model_dump()}
        except TestServiceError as e:
            logger.error(f"WebUI: TestServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error running test: {e}", exc_info=True)
            clear_correlation_id()
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/api/webui/policies/{policy_id}/tests/run")
    async def run_all_tests(policy_id: str):
        """Run all tests for a policy."""
        logger.info(f"WebUI: Running all tests: policy_id={policy_id}")
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting test suite with correlation_id={correlation_id}")
            
            result = await test_service.run_all_tests(policy_id)
            logger.info(f"WebUI: Test suite completed: passed={result.passed}, failed={result.failed}")
            
            clear_correlation_id()
            return {"success": True, "data": result.model_dump()}
        except TestServiceError as e:
            logger.error(f"WebUI: TestServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            raise HTTPException(status_code=400, detail={"error_code": e.error_code, "message": e.message})
        except Exception as e:
            logger.error(f"WebUI: Error running all tests: {e}", exc_info=True)
            clear_correlation_id()
            raise HTTPException(status_code=500, detail=str(e))
    
    # ==========================================================================
    # Logs Endpoints
    # ==========================================================================
    
    @app.post("/api/webui/logs")
    async def get_logs(request: LogsRequest):
        """Get system logs with filtering."""
        logs = ui_log_handler.get_logs(request.level_filter, request.logger_filter, request.limit)
        return {"success": True, "data": logs, "count": len(logs)}
    
    @app.get("/api/webui/logs/stats")
    async def get_log_stats():
        """Get log statistics."""
        stats = ui_log_handler.get_log_stats()
        total = sum(stats.values())
        return {"success": True, "data": {"stats": stats, "total": total}}
    
    @app.delete("/api/webui/logs")
    async def clear_logs():
        """Clear all logs."""
        ui_log_handler.logs.clear()
        logger.info("WebUI: Logs cleared by user")
        return {"success": True, "message": "Logs cleared"}
    
    # ==========================================================================
    # Static Files & SPA Fallback
    # ==========================================================================
    
    # Mount static files for Vue.js frontend
    static_dir = Path(__file__).parent / "static"
    if static_dir.exists():
        # Mount static directory for any static assets
        app.mount("/static", StaticFiles(directory=static_dir), name="static")
        
        @app.get("/")
        async def serve_index():
            """Serve the Vue.js SPA index.html."""
            return FileResponse(static_dir / "index.html")
    
    logger.info("WebUI application created successfully")
    return app


# Create default app instance
app = create_webui_app()


def launch_webui(
    policy_store: Optional[PolicyStore] = None,
    test_case_store: Optional[TestCaseStore] = None,
    host: str = "0.0.0.0",
    port: int = 7860,
) -> None:
    """
    Launch the WebUI application.
    
    Args:
        policy_store: Optional PolicyStore instance
        test_case_store: Optional TestCaseStore instance
        host: Host to bind to
        port: Port to listen on
    """
    import uvicorn
    
    logger.info(f"Launching WebUI on {host}:{port}")
    webui_app = create_webui_app(policy_store, test_case_store)
    uvicorn.run(webui_app, host=host, port=port)


if __name__ == "__main__":
    launch_webui()
