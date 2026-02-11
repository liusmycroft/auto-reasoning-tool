"""
Logging Configuration for SMT Guardrails.

This module provides centralized logging configuration with:
- Structured logging format
- File and console handlers
- Log rotation
- Performance metrics logging
- JSON structured logging support
- Request tracing with correlation IDs
"""

import json
import logging
import logging.handlers
import os
import sys
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


# Default log format with detailed information for debugging
DEFAULT_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)-30s | "
    "%(funcName)-20s | %(message)s"
)

# Detailed format for file logging
FILE_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | "
    "%(funcName)s | %(message)s"
)

# Simple format for console
CONSOLE_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"

# JSON format for structured logging
JSON_FORMAT = "json"

# Thread-local storage for correlation IDs
_correlation_id = threading.local()


def get_correlation_id() -> Optional[str]:
    """Get the current correlation ID for request tracing."""
    return getattr(_correlation_id, 'value', None)


def set_correlation_id(correlation_id: Optional[str] = None) -> str:
    """Set a correlation ID for request tracing. Generates one if not provided."""
    if correlation_id is None:
        correlation_id = str(uuid.uuid4())[:8]
    _correlation_id.value = correlation_id
    return correlation_id


def clear_correlation_id() -> None:
    """Clear the current correlation ID."""
    if hasattr(_correlation_id, 'value'):
        delattr(_correlation_id, 'value')


@contextmanager
def correlation_context(correlation_id: Optional[str] = None):
    """Context manager for correlation ID scope."""
    old_id = get_correlation_id()
    try:
        set_correlation_id(correlation_id)
        yield get_correlation_id()
    finally:
        if old_id:
            set_correlation_id(old_id)
        else:
            clear_correlation_id()


class CorrelationFilter(logging.Filter):
    """Filter that adds correlation ID to log records."""
    
    def filter(self, record):
        record.correlation_id = get_correlation_id() or '-'
        return True


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging."""
    
    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            'timestamp': datetime.fromtimestamp(record.created).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
            'correlation_id': getattr(record, 'correlation_id', '-'),
        }
        
        # Add exception info if present
        if record.exc_info:
            log_data['exception'] = self.formatException(record.exc_info)
        
        # Add extra fields
        for key, value in record.__dict__.items():
            if key not in ('name', 'msg', 'args', 'created', 'filename', 'funcName',
                          'levelname', 'levelno', 'lineno', 'module', 'msecs',
                          'pathname', 'process', 'processName', 'relativeCreated',
                          'stack_info', 'exc_info', 'exc_text', 'thread', 'threadName',
                          'correlation_id', 'message'):
                if not key.startswith('_'):
                    log_data[key] = value
        
        return json.dumps(log_data, ensure_ascii=False, default=str)


def setup_logging(
    log_level: str = "INFO",
    log_dir: Optional[str] = None,
    log_to_console: bool = True,
    log_to_file: bool = True,
    max_bytes: int = 10 * 1024 * 1024,  # 10MB
    backup_count: int = 5,
    json_format: bool = False,
) -> logging.Logger:
    """
    Setup logging configuration for the application.
    
    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_dir: Directory for log files (default: logs/)
        log_to_console: Whether to log to console
        log_to_file: Whether to log to file
        max_bytes: Maximum size of each log file
        backup_count: Number of backup files to keep
        json_format: Whether to use JSON format for file logs
        
    Returns:
        Root logger instance
    """
    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    
    # Remove existing handlers
    root_logger.handlers.clear()
    
    # Add correlation filter to root logger
    correlation_filter = CorrelationFilter()
    
    # Console handler
    if log_to_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(logging.Formatter(CONSOLE_FORMAT))
        console_handler.addFilter(correlation_filter)
        root_logger.addHandler(console_handler)
    
    # File handler with rotation
    if log_to_file:
        log_dir = log_dir or "logs"
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
        
        # Main log file
        main_log_file = log_path / "smt_guardrails.log"
        file_handler = logging.handlers.RotatingFileHandler(
            main_log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        if json_format:
            file_handler.setFormatter(JSONFormatter())
        else:
            file_handler.setFormatter(logging.Formatter(FILE_FORMAT))
        file_handler.addFilter(correlation_filter)
        root_logger.addHandler(file_handler)
        
        # Error log file (only ERROR and above)
        error_log_file = log_path / "smt_guardrails_error.log"
        error_handler = logging.handlers.RotatingFileHandler(
            error_log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(logging.Formatter(FILE_FORMAT))
        error_handler.addFilter(correlation_filter)
        root_logger.addHandler(error_handler)
        
        # Debug log file (DEBUG level only for detailed troubleshooting)
        debug_log_file = log_path / "smt_guardrails_debug.log"
        debug_handler = logging.handlers.RotatingFileHandler(
            debug_log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        debug_handler.setLevel(logging.DEBUG)
        debug_handler.setFormatter(logging.Formatter(FILE_FORMAT))
        debug_handler.addFilter(correlation_filter)
        root_logger.addHandler(debug_handler)
    
    return root_logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger with the specified name.
    
    Args:
        name: Logger name (typically __name__)
        
    Returns:
        Logger instance
    """
    return logging.getLogger(name)


class PerformanceLogger:
    """
    Context manager for logging performance metrics.
    
    Usage:
        with PerformanceLogger(logger, "operation_name") as perf:
            # do something
            perf.add_metric("items_processed", 100)
    """
    
    def __init__(self, logger: logging.Logger, operation: str):
        self.logger = logger
        self.operation = operation
        self.start_time: Optional[datetime] = None
        self.metrics: dict = {}
    
    def __enter__(self):
        self.start_time = datetime.now()
        self.logger.debug(f"Starting operation: {self.operation}")
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        duration = (datetime.now() - self.start_time).total_seconds() * 1000
        
        if exc_type is not None:
            self.logger.error(
                f"Operation failed: {self.operation} | "
                f"duration={duration:.2f}ms | "
                f"error={exc_type.__name__}: {exc_val}"
            )
        else:
            metrics_str = " | ".join(f"{k}={v}" for k, v in self.metrics.items())
            self.logger.info(
                f"Operation completed: {self.operation} | "
                f"duration={duration:.2f}ms"
                + (f" | {metrics_str}" if metrics_str else "")
            )
        
        return False  # Don't suppress exceptions
    
    def add_metric(self, name: str, value) -> None:
        """Add a metric to be logged."""
        self.metrics[name] = value


class OperationLogger:
    """
    Enhanced operation logger with detailed step tracking.
    
    Usage:
        op_logger = OperationLogger(logger, "validate_answer", policy_id=policy_id)
        op_logger.start()
        op_logger.step("loading_policy", "Loading policy data")
        op_logger.step("analyzing_answer", "Analyzing LLM answer")
        op_logger.complete(status="VALID", findings_count=3)
    """
    
    def __init__(self, logger: logging.Logger, operation: str, **context):
        self.logger = logger
        self.operation = operation
        self.context = context
        self.start_time: Optional[datetime] = None
        self.steps: List[Dict[str, Any]] = []
        self.current_step: Optional[str] = None
        self.step_start_time: Optional[datetime] = None
    
    def start(self) -> 'OperationLogger':
        """Start the operation."""
        self.start_time = datetime.now()
        context_str = ", ".join(f"{k}={v}" for k, v in self.context.items())
        self.logger.info(f"[START] {self.operation} | {context_str}")
        return self
    
    def step(self, step_name: str, description: str = "", **step_context) -> None:
        """Log a step within the operation."""
        now = datetime.now()
        
        # Complete previous step if any
        if self.current_step and self.step_start_time:
            step_duration = (now - self.step_start_time).total_seconds() * 1000
            self.steps.append({
                'name': self.current_step,
                'duration_ms': step_duration
            })
        
        self.current_step = step_name
        self.step_start_time = now
        
        step_context_str = ", ".join(f"{k}={v}" for k, v in step_context.items())
        self.logger.debug(
            f"[STEP] {self.operation}.{step_name} | {description}"
            + (f" | {step_context_str}" if step_context_str else "")
        )
    
    def complete(self, **result_context) -> None:
        """Complete the operation successfully."""
        now = datetime.now()
        
        # Complete last step
        if self.current_step and self.step_start_time:
            step_duration = (now - self.step_start_time).total_seconds() * 1000
            self.steps.append({
                'name': self.current_step,
                'duration_ms': step_duration
            })
        
        total_duration = (now - self.start_time).total_seconds() * 1000
        result_str = ", ".join(f"{k}={v}" for k, v in result_context.items())
        steps_str = ", ".join(f"{s['name']}={s['duration_ms']:.1f}ms" for s in self.steps)
        
        self.logger.info(
            f"[COMPLETE] {self.operation} | duration={total_duration:.2f}ms | {result_str}"
            + (f" | steps=[{steps_str}]" if steps_str else "")
        )
    
    def fail(self, error: Exception, **error_context) -> None:
        """Log operation failure."""
        now = datetime.now()
        total_duration = (now - self.start_time).total_seconds() * 1000 if self.start_time else 0
        error_context_str = ", ".join(f"{k}={v}" for k, v in error_context.items())
        
        self.logger.error(
            f"[FAILED] {self.operation} | duration={total_duration:.2f}ms | "
            f"error={type(error).__name__}: {error}"
            + (f" | {error_context_str}" if error_context_str else "")
        )


def log_function_call(logger: logging.Logger):
    """
    Decorator for logging function calls with parameters and results.
    
    Usage:
        @log_function_call(logger)
        def my_function(arg1, arg2):
            return result
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            func_name = func.__name__
            # Log function entry
            args_str = ", ".join(repr(a)[:50] for a in args[:3])
            kwargs_str = ", ".join(f"{k}={repr(v)[:30]}" for k, v in list(kwargs.items())[:3])
            params = ", ".join(filter(None, [args_str, kwargs_str]))
            logger.debug(f"[CALL] {func_name}({params})")
            
            start_time = datetime.now()
            try:
                result = func(*args, **kwargs)
                duration = (datetime.now() - start_time).total_seconds() * 1000
                result_str = repr(result)[:100] if result is not None else "None"
                logger.debug(f"[RETURN] {func_name} | duration={duration:.2f}ms | result={result_str}")
                return result
            except Exception as e:
                duration = (datetime.now() - start_time).total_seconds() * 1000
                logger.error(f"[ERROR] {func_name} | duration={duration:.2f}ms | error={type(e).__name__}: {e}")
                raise
        return wrapper
    return decorator
