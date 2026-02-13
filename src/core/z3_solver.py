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
        logger.info(f"Z3求解器: 开始SAT检查, timeout={options.timeout_ms}ms, 代码长度={len(smt_code)}字符")
        
        try:
            # Create solver with options
            solver = z3.Solver()
            
            # Set timeout (Z3 uses milliseconds)
            solver.set("timeout", options.timeout_ms)
            
            # Enable UNSAT core production if requested
            if options.produce_unsat_cores:
                solver.set("unsat_core", True)
            
            # Parse and add assertions from SMT-LIB code
            try:
                parse_start = time.time()
                assertions = z3.parse_smt2_string(smt_code)
                parse_time = (time.time() - parse_start) * 1000
                logger.info(f"Z3求解器: SMT-LIB解析完成, {len(assertions)}个断言, 耗时{parse_time:.2f}ms")
            except z3.Z3Exception as e:
                logger.error(f"Z3求解器: SMT-LIB解析失败: {e}")
                logger.info(f"Z3求解器: 失败的SMT代码(前500字符): {smt_code[:500]}")
                return SolverResult(
                    type=SolverResultType.UNKNOWN,
                    reason=f"Failed to parse SMT-LIB code: {str(e)}",
                )
            
            # Add assertions with tracking for UNSAT core
            if options.produce_unsat_cores:
                for i, assertion in enumerate(assertions):
                    tracker = z3.Bool(f"__track_{i}")
                    solver.assert_and_track(assertion, tracker)
                logger.info(f"Z3求解器: 添加了{len(assertions)}个带追踪的断言")
            else:
                solver.add(assertions)
                logger.info(f"Z3求解器: 添加了{len(assertions)}个断言")
            
            # Check satisfiability
            logger.info("Z3求解器: 调用check()...")
            check_start = time.time()
            result = solver.check()
            check_time = (time.time() - check_start) * 1000
            logger.info(f"Z3求解器: check()完成, 耗时{check_time:.2f}ms")
            
            if result == z3.sat:
                logger.info(f"Z3求解器: 结果=SAT(可满足), 耗时={check_time:.2f}ms")
                # Extract model if requested
                model_str = None
                if options.produce_models:
                    model = solver.model()
                    model_str = self._format_model(model)
                    logger.info(f"Z3求解器: 提取模型, {len(model.decls())}个声明")
                    logger.info(f"Z3求解器: 模型内容:\n{model_str}")
                
                return SolverResult(
                    type=SolverResultType.SAT,
                    model=model_str,
                )
            
            elif result == z3.unsat:
                logger.info(f"Z3求解器: 结果=UNSAT(不可满足), 耗时={check_time:.2f}ms")
                # Extract UNSAT core if requested
                unsat_core = None
                if options.produce_unsat_cores:
                    core = solver.unsat_core()
                    unsat_core = [str(c) for c in core]
                    logger.info(f"Z3求解器: UNSAT Core({len(unsat_core)}个元素): {unsat_core}")
                
                return SolverResult(
                    type=SolverResultType.UNSAT,
                    unsat_core=unsat_core,
                )
            
            else:  # unknown
                reason = solver.reason_unknown()
                logger.info(f"Z3求解器: 结果=UNKNOWN, 耗时={check_time:.2f}ms, 原因={reason}")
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
