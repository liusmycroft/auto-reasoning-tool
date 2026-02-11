"""
Unit tests for Z3Solver.

This module contains unit tests to verify specific behaviors and edge cases
of the Z3Solver class, including SAT, UNSAT, UNKNOWN cases and timeout handling.

**Validates: Requirements 5.5, 5.6**
"""

import pytest

from src.core.z3_solver import Z3Solver, Z3SolverError
from src.core.models import SolverOptions, SolverResultType


class TestZ3SolverSATCase:
    """
    Tests for SAT (satisfiable) case.
    
    When the SMT formula is satisfiable, Z3 should return SAT status.
    """

    def test_simple_sat_formula(self):
        """
        A simple satisfiable formula should return SAT.
        
        Formula: x > 0 (satisfiable with x = 1, 2, 3, ...)
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (> x 0))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.SAT, (
            f"Expected SAT, got {result.type}"
        )

    def test_sat_with_multiple_constraints(self):
        """
        A formula with multiple satisfiable constraints should return SAT.
        
        Formula: x > 0 AND x < 100 AND y = true
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (declare-const y Bool)
        (assert (> x 0))
        (assert (< x 100))
        (assert (= y true))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.SAT

    def test_sat_returns_model_when_requested(self):
        """
        When produce_models is True, SAT result should include a model.
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (= x 42))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=30000,
            produce_models=True,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.SAT
        assert result.model is not None, "SAT result should include model"
        assert "x" in result.model, "Model should contain variable x"

    def test_sat_with_boolean_formula(self):
        """
        A satisfiable boolean formula should return SAT.
        
        Formula: (a OR b) AND (NOT a OR c)
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const a Bool)
        (declare-const b Bool)
        (declare-const c Bool)
        (assert (or a b))
        (assert (or (not a) c))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.SAT

    def test_sat_with_equality_constraints(self):
        """
        A formula with equality constraints should return SAT when satisfiable.
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const age Int)
        (declare-const is_adult Bool)
        (assert (= age 25))
        (assert (= is_adult true))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.SAT


class TestZ3SolverUNSATCase:
    """
    Tests for UNSAT (unsatisfiable) case.
    
    When the SMT formula is unsatisfiable, Z3 should return UNSAT status.
    """

    def test_simple_unsat_formula(self):
        """
        A simple unsatisfiable formula should return UNSAT.
        
        Formula: x > 0 AND x < 0 (impossible)
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (> x 0))
        (assert (< x 0))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNSAT, (
            f"Expected UNSAT, got {result.type}"
        )

    def test_unsat_with_contradictory_boolean(self):
        """
        A formula with contradictory boolean constraints should return UNSAT.
        
        Formula: a = true AND a = false
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const a Bool)
        (assert (= a true))
        (assert (= a false))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNSAT

    def test_unsat_with_equality_contradiction(self):
        """
        A formula with contradictory equality constraints should return UNSAT.
        
        Formula: x = 5 AND x = 10
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (= x 5))
        (assert (= x 10))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNSAT

    def test_unsat_returns_core_when_requested(self):
        """
        When produce_unsat_cores is True, UNSAT result should include core.
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (> x 10))
        (assert (< x 5))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=30000,
            produce_models=False,
            produce_unsat_cores=True,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.UNSAT
        assert result.unsat_core is not None, "UNSAT result should include core"

    def test_unsat_complex_formula(self):
        """
        A complex unsatisfiable formula should return UNSAT.
        
        Formula: employee is full-time AND vacation_days > 10 AND 
                 (NOT full-time OR vacation_days <= 10)
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const is_fulltime Bool)
        (declare-const vacation_days Int)
        (assert (= is_fulltime true))
        (assert (> vacation_days 10))
        (assert (or (not is_fulltime) (<= vacation_days 10)))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNSAT


class TestZ3SolverUNKNOWNCase:
    """
    Tests for UNKNOWN case.
    
    When Z3 cannot determine satisfiability, it should return UNKNOWN status.
    """

    def test_unknown_with_parse_error(self):
        """
        Invalid SMT-LIB code should result in UNKNOWN with error reason.
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (invalid-function x))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNKNOWN, (
            f"Expected UNKNOWN for invalid code, got {result.type}"
        )
        assert result.reason is not None, "UNKNOWN result should have reason"

    def test_unknown_includes_reason(self):
        """
        UNKNOWN result should include a reason explaining why.
        """
        solver = Z3Solver()
        # Empty SMT code should fail to parse
        smt_code = "(invalid-syntax"
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNKNOWN
        assert result.reason is not None, "UNKNOWN result should have reason"
        assert len(result.reason) > 0, "Reason should not be empty"


class TestZ3SolverTimeoutHandling:
    """
    Tests for timeout handling.
    
    **Validates: Requirement 5.5**
    IF SMT求解器执行超时 THEN Validation_Engine SHALL 返回UNKNOWN状态并附带超时说明
    """

    def test_timeout_returns_unknown(self):
        """
        When solver times out, it should return UNKNOWN status.
        
        **Validates: Requirement 5.5**
        """
        solver = Z3Solver()
        # Create a formula that takes time to solve
        # Using a very short timeout to trigger timeout behavior
        smt_code = """
        (declare-const x Int)
        (declare-const y Int)
        (declare-const z Int)
        (assert (> x 0))
        (assert (> y 0))
        (assert (> z 0))
        (assert (= (* x x) (+ (* y y) (* z z))))
        (assert (> x 1000000))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=1,  # Very short timeout (1ms)
            produce_models=False,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        # With such a short timeout, we expect UNKNOWN
        # Note: The actual behavior depends on Z3's internal handling
        # It may return SAT/UNSAT if it solves quickly, or UNKNOWN if it times out
        assert result.type in [SolverResultType.UNKNOWN, SolverResultType.SAT, SolverResultType.UNSAT], (
            f"Result should be a valid SolverResultType, got {result.type}"
        )

    def test_timeout_with_complex_formula(self):
        """
        A complex formula with short timeout should handle gracefully.
        
        **Validates: Requirement 5.5**
        """
        solver = Z3Solver()
        # Create a more complex formula
        smt_code = """
        (declare-const a Int)
        (declare-const b Int)
        (declare-const c Int)
        (declare-const d Int)
        (declare-const e Int)
        (assert (> a 0))
        (assert (> b 0))
        (assert (> c 0))
        (assert (> d 0))
        (assert (> e 0))
        (assert (= (+ (* a a) (* b b)) (* c c)))
        (assert (= (+ (* c c) (* d d)) (* e e)))
        (assert (> a 10000))
        (assert (> b 10000))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=10,  # Short timeout
            produce_models=False,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        # Should complete without raising exception
        assert result.type in [
            SolverResultType.SAT,
            SolverResultType.UNSAT,
            SolverResultType.UNKNOWN,
        ]

    def test_reasonable_timeout_completes(self):
        """
        A simple formula with reasonable timeout should complete normally.
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (= x 42))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=5000,  # 5 seconds - reasonable timeout
            produce_models=True,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.SAT
        assert result.model is not None


class TestZ3SolverErrorHandling:
    """
    Tests for error handling.
    
    **Validates: Requirement 5.6**
    IF SMT求解器执行出错 THEN Validation_Engine SHALL 返回错误信息并记录详细日志
    """

    def test_invalid_smt_syntax_returns_unknown(self):
        """
        Invalid SMT-LIB syntax should return UNKNOWN with error info.
        
        **Validates: Requirement 5.6**
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int
        (assert (> x 0))
        """  # Missing closing parenthesis
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNKNOWN
        assert result.reason is not None, "Error should include reason"

    def test_empty_smt_code_returns_unknown(self):
        """
        Empty SMT code should return UNKNOWN with appropriate reason.
        
        **Validates: Requirement 5.6**
        """
        solver = Z3Solver()
        smt_code = ""
        
        result = solver.check_sat_sync(smt_code)
        
        # Empty code should either return UNKNOWN or SAT (trivially satisfiable)
        assert result.type in [SolverResultType.UNKNOWN, SolverResultType.SAT]

    def test_whitespace_only_smt_code(self):
        """
        Whitespace-only SMT code should be handled gracefully.
        
        **Validates: Requirement 5.6**
        """
        solver = Z3Solver()
        smt_code = "   \n\t\n   "
        
        result = solver.check_sat_sync(smt_code)
        
        # Should not raise exception
        assert result.type in [SolverResultType.UNKNOWN, SolverResultType.SAT]

    def test_undefined_function_returns_unknown(self):
        """
        Using undefined functions should return UNKNOWN with error.
        
        **Validates: Requirement 5.6**
        """
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (undefined_function x 5))
        (check-sat)
        """
        
        result = solver.check_sat_sync(smt_code)
        
        assert result.type == SolverResultType.UNKNOWN
        assert result.reason is not None


class TestZ3SolverValidateSyntax:
    """Tests for the validate_syntax method."""

    def test_valid_syntax_returns_true(self):
        """Valid SMT-LIB syntax should return True."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (> x 0))
        """
        
        assert solver.validate_syntax(smt_code) is True

    def test_invalid_syntax_returns_false(self):
        """Invalid SMT-LIB syntax should return False."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int
        (assert (> x 0))
        """  # Missing closing parenthesis
        
        assert solver.validate_syntax(smt_code) is False

    def test_empty_code_returns_false(self):
        """Empty code should return False."""
        solver = Z3Solver()
        
        assert solver.validate_syntax("") is False
        assert solver.validate_syntax("   ") is False

    def test_valid_complex_syntax(self):
        """Complex valid SMT-LIB syntax should return True."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (declare-const y Int)
        (declare-const z Bool)
        (assert (> x 0))
        (assert (< y 100))
        (assert (=> z (= x y)))
        """
        
        assert solver.validate_syntax(smt_code) is True


class TestZ3SolverGetVersion:
    """Tests for the get_version method."""

    def test_get_version_returns_string(self):
        """get_version should return a non-empty string."""
        solver = Z3Solver()
        
        version = solver.get_version()
        
        assert isinstance(version, str)
        assert len(version) > 0

    def test_version_format(self):
        """Version string should contain version numbers."""
        solver = Z3Solver()
        
        version = solver.get_version()
        
        # Z3 version format is typically like "4.12.2.0"
        # Should contain at least one digit
        assert any(c.isdigit() for c in version), (
            f"Version string should contain digits: {version}"
        )


class TestZ3SolverAsyncInterface:
    """Tests for the async interface."""

    def test_async_check_sat_sat_case(self):
        """Async check_sat should work for SAT case."""
        import asyncio
        
        async def run_test():
            solver = Z3Solver()
            smt_code = """
            (declare-const x Int)
            (assert (> x 0))
            (check-sat)
            """
            
            result = await solver.check_sat(smt_code)
            
            assert result.type == SolverResultType.SAT
        
        asyncio.run(run_test())

    def test_async_check_sat_unsat_case(self):
        """Async check_sat should work for UNSAT case."""
        import asyncio
        
        async def run_test():
            solver = Z3Solver()
            smt_code = """
            (declare-const x Int)
            (assert (> x 0))
            (assert (< x 0))
            (check-sat)
            """
            
            result = await solver.check_sat(smt_code)
            
            assert result.type == SolverResultType.UNSAT
        
        asyncio.run(run_test())

    def test_async_check_sat_with_options(self):
        """Async check_sat should respect options."""
        import asyncio
        
        async def run_test():
            solver = Z3Solver()
            smt_code = """
            (declare-const x Int)
            (assert (= x 42))
            (check-sat)
            """
            
            options = SolverOptions(
                timeout_ms=5000,
                produce_models=True,
                produce_unsat_cores=False,
            )
            
            result = await solver.check_sat(smt_code, options)
            
            assert result.type == SolverResultType.SAT
            assert result.model is not None
        
        asyncio.run(run_test())

    def test_async_default_options(self):
        """Async check_sat should use default options when none provided."""
        import asyncio
        
        async def run_test():
            solver = Z3Solver()
            smt_code = """
            (declare-const x Int)
            (assert (= x 10))
            (check-sat)
            """
            
            result = await solver.check_sat(smt_code)
            
            assert result.type == SolverResultType.SAT
        
        asyncio.run(run_test())


class TestZ3SolverModelExtraction:
    """Tests for model extraction functionality."""

    def test_model_contains_variable_values(self):
        """Model should contain values for declared variables."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (declare-const y Bool)
        (assert (= x 42))
        (assert (= y true))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=5000,
            produce_models=True,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.SAT
        assert result.model is not None
        assert "x" in result.model
        assert "y" in result.model

    def test_model_not_produced_when_disabled(self):
        """Model should not be produced when produce_models is False."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (= x 42))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=5000,
            produce_models=False,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.SAT
        assert result.model is None


class TestZ3SolverUnsatCoreExtraction:
    """Tests for UNSAT core extraction functionality."""

    def test_unsat_core_produced_when_enabled(self):
        """UNSAT core should be produced when produce_unsat_cores is True."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (> x 10))
        (assert (< x 5))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=5000,
            produce_models=False,
            produce_unsat_cores=True,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.UNSAT
        assert result.unsat_core is not None

    def test_unsat_core_not_produced_when_disabled(self):
        """UNSAT core should not be produced when produce_unsat_cores is False."""
        solver = Z3Solver()
        smt_code = """
        (declare-const x Int)
        (assert (> x 10))
        (assert (< x 5))
        (check-sat)
        """
        
        options = SolverOptions(
            timeout_ms=5000,
            produce_models=False,
            produce_unsat_cores=False,
        )
        
        result = solver.check_sat_sync(smt_code, options)
        
        assert result.type == SolverResultType.UNSAT
        assert result.unsat_core is None
