"""
Z3 Solver Adapter for SMT Guardrails.

This module provides a wrapper around the Z3 SMT solver,
handling satisfiability checking, timeout management,
UNSAT core extraction, and model extraction.
"""

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import z3

from src.core.models import SolverOptions, SolverResult, SolverResultType

# Configure logger for this module
logger = logging.getLogger(__name__)


class Z3SolverError(Exception):
    """Exception raised for Z3 solver errors."""

    pass


class Z3Solver:
    """
    Adapter for the Z3 SMT solver.
    
    Provides methods to check satisfiability of SMT-LIB code,
    extract models when satisfiable, and extract UNSAT cores
    when unsatisfiable.
    """

    def __init__(self):
        """Initialize the Z3Solver."""
        self._executor = ThreadPoolExecutor(max_workers=4)

    def get_version(self) -> str:
        """
        Get the Z3 solver version.
        
        Returns:
            Version string of the Z3 solver.
        """
        return z3.get_version_string()

    def validate_syntax(self, smt_code: str) -> bool:
        """
        Validate SMT-LIB syntax by attempting to parse it.
        
        Args:
            smt_code: SMT-LIB code to validate.
            
        Returns:
            True if syntax is valid, False otherwise.
        """
        if not smt_code or not smt_code.strip():
            return False
        
        try:
            # Create a fresh context for parsing
            ctx = z3.Context()
            # Try to parse the SMT-LIB code
            z3.parse_smt2_string(smt_code, ctx=ctx)
            return True
        except z3.Z3Exception:
            return False
        except Exception:
            return False

    def _check_sat_sync(
        self,
        smt_code: str,
        options: SolverOptions,
    ) -> SolverResult:
        """
        Synchronous implementation of satisfiability checking.
        
        Args:
            smt_code: SMT-LIB code to check.
            options: Solver options including timeout.
            
        Returns:
            SolverResult with the check result.
        """
        logger.debug(f"Starting SAT check: timeout={options.timeout_ms}ms, code_length={len(smt_code)}, produce_unsat_cores={options.produce_unsat_cores}, produce_models={options.produce_models}")
        
        try:
            # Create solver with options
            solver = z3.Solver()
            
            # Set timeout (Z3 uses milliseconds)
            solver.set("timeout", options.timeout_ms)
            logger.debug(f"Z3 solver configured: timeout={options.timeout_ms}ms")
            
            # Enable UNSAT core production if requested
            if options.produce_unsat_cores:
                solver.set("unsat_core", True)
                logger.debug("UNSAT core production enabled")
            
            # Parse and add assertions from SMT-LIB code
            try:
                logger.debug("Parsing SMT-LIB code...")
                parse_start = time.time() if 'time' in dir() else None
                assertions = z3.parse_smt2_string(smt_code)
                parse_time = (time.time() - parse_start) * 1000 if parse_start else 0
                logger.debug(f"SMT-LIB parsed successfully: {len(assertions)} assertions in {parse_time:.2f}ms")
            except z3.Z3Exception as e:
                logger.error(f"SMT-LIB parse error: {e}")
                logger.debug(f"Failed SMT code (first 500 chars): {smt_code[:500]}")
                return SolverResult(
                    type=SolverResultType.UNKNOWN,
                    reason=f"Failed to parse SMT-LIB code: {str(e)}",
                )
            
            # Add assertions with tracking for UNSAT core
            if options.produce_unsat_cores:
                for i, assertion in enumerate(assertions):
                    # Use assertion tracking for UNSAT core extraction
                    tracker = z3.Bool(f"__track_{i}")
                    solver.assert_and_track(assertion, tracker)
                logger.debug(f"Added {len(assertions)} tracked assertions")
            else:
                solver.add(assertions)
                logger.debug(f"Added {len(assertions)} assertions")
            
            # Check satisfiability
            logger.debug("Calling Z3 check()...")
            check_start = time.time() if 'time' in dir() else None
            result = solver.check()
            check_time = (time.time() - check_start) * 1000 if check_start else 0
            logger.debug(f"Z3 check() completed in {check_time:.2f}ms")
            
            if result == z3.sat:
                logger.info(f"SAT check result: SATISFIABLE (check_time={check_time:.2f}ms)")
                # Extract model if requested
                model_str = None
                if options.produce_models:
                    model = solver.model()
                    model_str = self._format_model(model)
                    logger.debug(f"Model extracted: {len(model_str)} characters, {len(model.decls())} declarations")
                
                return SolverResult(
                    type=SolverResultType.SAT,
                    model=model_str,
                )
            
            elif result == z3.unsat:
                logger.info(f"SAT check result: UNSATISFIABLE (check_time={check_time:.2f}ms)")
                # Extract UNSAT core if requested
                unsat_core = None
                if options.produce_unsat_cores:
                    core = solver.unsat_core()
                    unsat_core = [str(c) for c in core]
                    logger.debug(f"UNSAT core extracted: {len(unsat_core)} elements")
                    if unsat_core:
                        logger.debug(f"UNSAT core elements: {unsat_core[:5]}{'...' if len(unsat_core) > 5 else ''}")
                
                return SolverResult(
                    type=SolverResultType.UNSAT,
                    unsat_core=unsat_core,
                )
            
            else:  # unknown
                reason = solver.reason_unknown()
                logger.warning(f"SAT check result: UNKNOWN (check_time={check_time:.2f}ms, reason={reason})")
                return SolverResult(
                    type=SolverResultType.UNKNOWN,
                    reason=reason if reason else "Unknown reason",
                )
        
        except z3.Z3Exception as e:
            logger.error(f"Z3 exception during SAT check: {e}", exc_info=True)
            return SolverResult(
                type=SolverResultType.UNKNOWN,
                reason=f"Z3 error: {str(e)}",
            )
        except Exception as e:
            logger.error(f"Unexpected error during SAT check: {e}", exc_info=True)
            return SolverResult(
                type=SolverResultType.UNKNOWN,
                reason=f"Unexpected error: {str(e)}",
            )

    def _format_model(self, model: z3.ModelRef) -> str:
        """
        Format a Z3 model as a string.
        
        Args:
            model: Z3 model to format.
            
        Returns:
            Formatted model string.
        """
        if model is None:
            return ""
        
        lines = []
        for decl in model.decls():
            name = decl.name()
            # Skip internal tracking variables
            if name.startswith("__track_"):
                continue
            value = model[decl]
            lines.append(f"(define-fun {name} () {decl.range()} {value})")
        
        return "\n".join(lines)

    async def check_sat(
        self,
        smt_code: str,
        options: Optional[SolverOptions] = None,
    ) -> SolverResult:
        """
        Check satisfiability of SMT-LIB code asynchronously.
        
        This method runs the Z3 solver in a thread pool to avoid
        blocking the event loop.
        
        Args:
            smt_code: SMT-LIB code to check.
            options: Optional solver options. Defaults to SolverOptions().
            
        Returns:
            SolverResult containing the result type and additional info.
        """
        if options is None:
            options = SolverOptions()
        
        # Run the synchronous check in a thread pool
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            self._executor,
            self._check_sat_sync,
            smt_code,
            options,
        )
        
        return result

    def check_sat_sync(
        self,
        smt_code: str,
        options: Optional[SolverOptions] = None,
    ) -> SolverResult:
        """
        Check satisfiability of SMT-LIB code synchronously.
        
        Use this method when not in an async context.
        
        Args:
            smt_code: SMT-LIB code to check.
            options: Optional solver options. Defaults to SolverOptions().
            
        Returns:
            SolverResult containing the result type and additional info.
        """
        if options is None:
            options = SolverOptions()
        
        return self._check_sat_sync(smt_code, options)

    def __del__(self):
        """Clean up the thread pool executor."""
        if hasattr(self, "_executor"):
            self._executor.shutdown(wait=False)
