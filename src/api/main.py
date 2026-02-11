"""
FastAPI Application Setup for SMT Guardrails.

This module sets up the FastAPI application with:
- CORS middleware
- Error handling middleware
- API routes
- Service dependency injection
"""

import logging
import traceback
from contextlib import asynccontextmanager
from typing import Any, Callable, Optional

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routes import (
    policy_router,
    set_services,
    validation_router,
)
from src.services.policy_service import PolicyService, PolicyServiceError
from src.services.test_service import TestService, TestServiceError
from src.services.validation_service import ValidationService, ValidationServiceError
from src.storage.policy_store import PolicyStore
from src.storage.test_case_store import TestCaseStore


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ============================================================================
# Error Handling Middleware
# ============================================================================


class ErrorHandlingMiddleware:
    """
    Middleware for handling exceptions and converting them to proper HTTP responses.
    
    This middleware catches all unhandled exceptions and returns appropriate
    error responses with consistent format.
    """

    def __init__(self, app: Callable):
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: dict) -> None:
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except PolicyServiceError as e:
            logger.error(f"PolicyServiceError: {e.error_code} - {e.message}")
            response = self._create_error_response(
                status_code=self._get_status_code(e.error_code),
                error_code=e.error_code,
                message=e.message,
            )
            await response(scope, receive, send)
        except ValidationServiceError as e:
            logger.error(f"ValidationServiceError: {e.error_code} - {e.message}")
            response = self._create_error_response(
                status_code=self._get_status_code(e.error_code),
                error_code=e.error_code,
                message=e.message,
            )
            await response(scope, receive, send)
        except TestServiceError as e:
            logger.error(f"TestServiceError: {e.error_code} - {e.message}")
            response = self._create_error_response(
                status_code=self._get_status_code(e.error_code),
                error_code=e.error_code,
                message=e.message,
            )
            await response(scope, receive, send)
        except Exception as e:
            logger.error(f"Unhandled exception: {str(e)}\n{traceback.format_exc()}")
            response = self._create_error_response(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error_code="INTERNAL_ERROR",
                message="An internal error occurred",
                detail=str(e) if logger.isEnabledFor(logging.DEBUG) else None,
            )
            await response(scope, receive, send)

    def _get_status_code(self, error_code: str) -> int:
        """Map error codes to HTTP status codes."""
        not_found_codes = {
            "POLICY_NOT_FOUND",
            "POLICY_DOC_NOT_FOUND",
            "VAL_POLICY_NOT_FOUND",
            "TEST_NOT_FOUND",
            "TEST_POLICY_NOT_FOUND",
        }
        
        bad_request_codes = {
            "POLICY_NAME_EMPTY",
            "POLICY_NAME_DUPLICATE",
            "DOC_UNSUPPORTED_FORMAT",
            "DOC_EMPTY_CONTENT",
            "DOC_PARSE_ERROR",
            "DOC_TOO_LARGE",
            "VAL_EMPTY_ANSWER",
            "VAL_ANALYSIS_ERROR",
        }
        
        server_error_codes = {
            "TEST_EXECUTION_ERROR",
            "VAL_SOLVER_ERROR",
        }
        
        if error_code in not_found_codes:
            return status.HTTP_404_NOT_FOUND
        elif error_code in bad_request_codes:
            return status.HTTP_400_BAD_REQUEST
        elif error_code in server_error_codes:
            return status.HTTP_500_INTERNAL_SERVER_ERROR
        else:
            return status.HTTP_400_BAD_REQUEST

    def _create_error_response(
        self,
        status_code: int,
        error_code: str,
        message: str,
        detail: Optional[str] = None,
    ) -> JSONResponse:
        """Create a JSON error response."""
        content = {
            "error_code": error_code,
            "message": message,
        }
        if detail:
            content["detail"] = detail
        return JSONResponse(status_code=status_code, content=content)


# ============================================================================
# Application Factory
# ============================================================================


def create_app(
    policy_store: Optional[PolicyStore] = None,
    test_case_store: Optional[TestCaseStore] = None,
) -> FastAPI:
    """
    Create and configure the FastAPI application.
    
    Args:
        policy_store: Optional PolicyStore instance for dependency injection
        test_case_store: Optional TestCaseStore instance for dependency injection
        
    Returns:
        Configured FastAPI application
    """
    
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Application lifespan handler for startup/shutdown."""
        # Startup
        logger.info("Starting SMT Guardrails API...")
        
        # Initialize stores
        _policy_store = policy_store or PolicyStore()
        _test_case_store = test_case_store or TestCaseStore()
        
        # Initialize services with shared stores
        _policy_service = PolicyService(policy_store=_policy_store)
        _validation_service = ValidationService(policy_store=_policy_store)
        _test_service = TestService(
            test_case_store=_test_case_store,
            validation_service=_validation_service,
        )
        
        # Set services for routes
        set_services(_policy_service, _validation_service, _test_service)
        
        logger.info("SMT Guardrails API started successfully")
        
        yield
        
        # Shutdown
        logger.info("Shutting down SMT Guardrails API...")

    # Create FastAPI app
    app = FastAPI(
        title="SMT Guardrails API",
        description="""
SMT Guardrails is an SMT solver-based rule validation system for verifying 
LLM-generated answers against predefined rules.

## Features

- **Policy Management**: Create and manage automated reasoning policies
- **Document Parsing**: Upload documents containing rules and variable definitions
- **Validation**: Validate LLM answers against policy rules using SMT solving
- **Test Management**: Create and run test cases to verify policy configuration

## Validation Status Types

- **VALID**: Statement consistent with policy rules, mathematically provable
- **INVALID**: Statement contradicts policy rules, mathematically provable
- **SATISFIABLE**: Statement satisfies some rule interpretations
- **IMPOSSIBLE**: Cannot translate, premise or policy conflict
- **TRANSLATION_AMBIGUOUS**: Translation ambiguous, needs more context
- **TOO_COMPLEX**: Input too complex, exceeds processing time limit
- **NO_TRANSLATIONS**: Input unrelated to policy, cannot translate
        """,
        version="1.0.0",
        lifespan=lifespan,
    )

    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Configure appropriately for production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Add error handling middleware
    app.add_middleware(ErrorHandlingMiddleware)

    # Include routers
    app.include_router(policy_router, prefix="/api/v1")
    app.include_router(validation_router, prefix="/api/v1")

    # Health check endpoint
    @app.get("/health", tags=["Health"])
    async def health_check() -> dict:
        """Health check endpoint."""
        return {"status": "healthy", "service": "smt-guardrails"}

    # Root endpoint
    @app.get("/", tags=["Root"])
    async def root() -> dict:
        """Root endpoint with API information."""
        return {
            "name": "SMT Guardrails API",
            "version": "1.0.0",
            "docs": "/docs",
            "redoc": "/redoc",
        }

    return app


# Create default app instance
app = create_app()


# ============================================================================
# Main Entry Point
# ============================================================================


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "src.api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
