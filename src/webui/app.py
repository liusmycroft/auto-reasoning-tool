"""
SMT Guardrails Web UI using Gradio.

This module provides a web-based user interface for all system functionality:
- Policy management (create, list, delete)
- Document management (add, update, delete)
- Validation (single and batch)
- Test case management and execution
- System logs viewer with real-time updates
- Rules and variables viewer
"""

import asyncio
import json
import logging
from collections import deque
from datetime import datetime
from typing import List, Optional, Tuple

import gradio as gr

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
    
    def get_logs(self, level_filter: str = "ALL", logger_filter: str = "", limit: int = 100) -> str:
        """Get formatted logs with optional filtering."""
        filtered = []
        for log in reversed(list(self.logs)):
            # Level filter
            if level_filter != "ALL" and log['level'] != level_filter:
                continue
            # Logger name filter
            if logger_filter and logger_filter.lower() not in log['logger'].lower():
                continue
            filtered.append(log['formatted'])
            if len(filtered) >= limit:
                break
        return "\n".join(filtered) if filtered else "No logs available."
    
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
# Helper Functions
# =============================================================================


def run_async(coro):
    """Run async coroutine in sync context."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def format_json(data) -> str:
    """Format data as pretty JSON."""
    if hasattr(data, 'model_dump'):
        data = data.model_dump()
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def format_validation_result(result) -> str:
    """Format validation result for display."""
    status_emoji = {
        "VALID": "✅",
        "INVALID": "❌",
        "SATISFIABLE": "⚠️",
        "IMPOSSIBLE": "🚫",
        "TRANSLATION_AMBIGUOUS": "❓",
        "TOO_COMPLEX": "⏱️",
        "NO_TRANSLATIONS": "📭",
    }.get(result.status.value, "❓")
    
    lines = [
        f"## {status_emoji} 验证结果: {result.status.value}",
        f"",
        f"**策略ID**: `{result.policy_id}`",
        f"**置信度阈值**: {result.confidence_threshold}",
        f"**执行时间**: {result.execution_time_ms}ms",
        f"**时间戳**: {result.timestamp}",
        f"",
        f"### 📝 说明",
        f"> {result.explanation}",
    ]
    
    if result.findings:
        lines.append("")
        lines.append("### 🔍 发现")
        for i, finding in enumerate(result.findings, 1):
            finding_emoji = "✅" if finding.result.value == "VALID" else "❌"
            lines.append(f"")
            lines.append(f"**{i}. [{finding.type.value}]** {finding_emoji}")
            lines.append(f"- 文本: _{finding.text}_")
            lines.append(f"- 结果: {finding.result.value}")
            lines.append(f"- 置信度: {finding.confidence:.2%}")
            if finding.assignments:
                for assign in finding.assignments:
                    lines.append(f"- 变量赋值: `{assign.variable} = {assign.value}`")
    
    if result.violated_rules:
        lines.append("")
        lines.append("### ⚠️ 违规规则")
        for rule in result.violated_rules:
            lines.append(f"")
            lines.append(f"**规则ID**: `{rule.rule_id}`")
            lines.append(f"- 规则: {rule.rule_text}")
            lines.append(f"- 说明: {rule.explanation}")
    
    if result.hallucinated_statements:
        lines.append("")
        lines.append("### 🎭 幻觉陈述")
        for stmt in result.hallucinated_statements:
            lines.append(f"- **陈述**: {stmt.statement_text}")
            lines.append(f"  - 原因: {stmt.reason}")
    
    if result.debug_info:
        lines.append("")
        lines.append("### 🔧 调试信息")
        lines.append(f"**求解器版本**: {result.debug_info.solver_version}")
        lines.append("")
        lines.append("<details>")
        lines.append("<summary>SMT输入代码</summary>")
        lines.append("")
        lines.append("```smt2")
        lines.append(result.debug_info.smt_input[:2000])
        if len(result.debug_info.smt_input) > 2000:
            lines.append("... (truncated)")
        lines.append("```")
        lines.append("</details>")
    
    return "\n".join(lines)


def format_test_result(result) -> str:
    """Format test result for display."""
    status_emoji = "✅" if result.passed else "❌"
    lines = [
        f"## {status_emoji} 测试结果",
        f"",
        f"**测试用例ID**: `{result.test_case_id}`",
        f"**通过**: {'是' if result.passed else '否'}",
        f"**预期状态**: {result.expected_status.value}",
        f"**实际状态**: {result.actual_status.value}",
    ]
    
    if result.diff_explanation:
        lines.append("")
        lines.append("### 📊 差异说明")
        lines.append("```")
        lines.append(result.diff_explanation)
        lines.append("```")
    
    if result.debug_info:
        lines.append("")
        lines.append("### 🔧 调试信息")
        lines.append(f"**翻译详情**:")
        lines.append("```")
        lines.append(result.debug_info.translation_details)
        lines.append("```")
        if result.debug_info.rule_matches:
            lines.append("")
            lines.append("**规则匹配**:")
            for match in result.debug_info.rule_matches:
                lines.append(f"  - {match}")
        if result.debug_info.possible_causes:
            lines.append("")
            lines.append("**可能原因**:")
            for cause in result.debug_info.possible_causes:
                lines.append(f"  - {cause}")
    
    return "\n".join(lines)


# =============================================================================
# WebUI Application
# =============================================================================


def create_webui(
    policy_store: Optional[PolicyStore] = None,
    test_case_store: Optional[TestCaseStore] = None,
) -> gr.Blocks:
    """
    Create the Gradio WebUI application.
    
    Args:
        policy_store: Optional PolicyStore instance
        test_case_store: Optional TestCaseStore instance
        
    Returns:
        Gradio Blocks application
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
    
    # ==========================================================================
    # Policy Management Functions
    # ==========================================================================
    
    def list_policies() -> Tuple[str, List[List[str]]]:
        """List all policies."""
        logger.info("WebUI: Listing all policies")
        try:
            policies = run_async(policy_service.list_policies())
            logger.info(f"WebUI: Found {len(policies)} policies")
            
            if not policies:
                return "📭 没有找到策略。请创建一个新策略开始使用。", []
            
            table_data = []
            for p in policies:
                table_data.append([
                    p.id,
                    p.name,
                    p.description or "-",
                    str(len(p.documents)),
                    str(p.created_at)[:19],
                ])
            
            return f"✅ 找到 {len(policies)} 个策略。", table_data
        except Exception as e:
            logger.error(f"WebUI: Error listing policies: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}", []
    
    def create_policy(name: str, description: str) -> Tuple[str, List[List[str]]]:
        """Create a new policy."""
        logger.info(f"WebUI: Creating policy: name='{name}'")
        if not name.strip():
            return "❌ 错误: 策略名称不能为空。", []
        
        try:
            request = CreatePolicyRequest(name=name.strip(), description=description.strip() or None)
            policy = run_async(policy_service.create_policy(request))
            logger.info(f"WebUI: Policy created successfully: id={policy.id}")
            
            # Refresh policy list
            _, table_data = list_policies()
            return f"✅ 策略创建成功！\n\n**ID**: `{policy.id}`\n**名称**: {policy.name}", table_data
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            return f"❌ 错误 [{e.error_code}]: {e.message}", []
        except Exception as e:
            logger.error(f"WebUI: Error creating policy: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}", []
    
    def delete_policy(policy_id: str) -> Tuple[str, List[List[str]]]:
        """Delete a policy."""
        logger.info(f"WebUI: Deleting policy: id={policy_id}")
        if not policy_id.strip():
            return "❌ 错误: 请输入策略ID。", []
        
        try:
            run_async(policy_service.delete_policy(policy_id.strip()))
            logger.info(f"WebUI: Policy deleted successfully: id={policy_id}")
            
            # Refresh policy list
            _, table_data = list_policies()
            return f"✅ 策略删除成功！", table_data
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            return f"❌ 错误 [{e.error_code}]: {e.message}", []
        except Exception as e:
            logger.error(f"WebUI: Error deleting policy: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}", []
    
    def get_policy_details(policy_id: str) -> str:
        """Get policy details including rules and variables."""
        logger.info(f"WebUI: Getting policy details: id={policy_id}")
        if not policy_id.strip():
            return "请输入策略ID。"
        
        try:
            policy = run_async(policy_service.get_policy(policy_id.strip()))
            rules = run_async(policy_service.get_policy_rules(policy_id.strip()))
            variables = run_async(policy_service.get_policy_variables(policy_id.strip()))
            
            logger.info(f"WebUI: Policy details retrieved: {len(rules)} rules, {len(variables)} variables")
            
            lines = [
                f"# 📋 策略详情",
                f"",
                f"| 属性 | 值 |",
                f"|------|-----|",
                f"| **ID** | `{policy.id}` |",
                f"| **名称** | {policy.name} |",
                f"| **描述** | {policy.description or '无'} |",
                f"| **创建时间** | {policy.created_at} |",
                f"| **更新时间** | {policy.updated_at} |",
                f"| **文档数** | {len(policy.documents)} |",
                f"| **规则数** | {len(rules)} |",
                f"| **变量数** | {len(variables)} |",
                f"",
            ]
            
            if policy.documents:
                lines.append(f"## 📄 文档 ({len(policy.documents)})")
                lines.append("")
                lines.append("| 文件名 | ID | 格式 | 上传时间 |")
                lines.append("|--------|-----|------|----------|")
                for doc in policy.documents:
                    lines.append(f"| {doc.filename} | `{doc.id[:8]}...` | {doc.format} | {str(doc.uploaded_at)[:19]} |")
                lines.append("")
            
            if variables:
                lines.append(f"## 📊 变量 ({len(variables)})")
                lines.append("")
                lines.append("| 名称 | 类型 | 描述 |")
                lines.append("|------|------|------|")
                for var in variables:
                    v = var.variable
                    enum_info = ""
                    if v.enum_options:
                        enum_info = f" (选项: {', '.join(o.value for o in v.enum_options[:3])}{'...' if len(v.enum_options) > 3 else ''})"
                    lines.append(f"| `{v.name}` | {v.type.value} | {v.description[:50]}{enum_info} |")
                lines.append("")
            
            if rules:
                lines.append(f"## 📜 规则 ({len(rules)})")
                lines.append("")
                for i, rule in enumerate(rules, 1):
                    r = rule.rule
                    lines.append(f"### 规则 {i}: {r.type.value}")
                    lines.append(f"- **原文**: {r.source_text}")
                    if r.condition:
                        lines.append(f"- **条件**: {r.condition.subject} {r.condition.operator.value} {r.condition.object}")
                    lines.append(f"- **结论**: {r.conclusion.subject} → {r.conclusion.object}")
                    lines.append(f"- **引用变量**: {', '.join(r.referenced_variables) or '无'}")
                    lines.append("")
            
            return "\n".join(lines)
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error getting policy details: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}"
    
    # ==========================================================================
    # Document Management Functions
    # ==========================================================================
    
    def add_document(policy_id: str, filename: str, content: str) -> str:
        """Add a document to a policy."""
        logger.info(f"WebUI: Adding document: policy_id={policy_id}, filename={filename}, content_length={len(content)}")
        if not policy_id.strip():
            return "❌ 错误: 请输入策略ID。"
        if not filename.strip():
            return "❌ 错误: 请输入文件名。"
        if not content.strip():
            return "❌ 错误: 文档内容不能为空。"
        
        try:
            request = AddDocumentRequest(
                policy_id=policy_id.strip(),
                content=content,
                filename=filename.strip(),
            )
            policy = run_async(policy_service.add_document(request))
            
            # Get extracted rules and variables count
            rules = run_async(policy_service.get_policy_rules(policy_id.strip()))
            variables = run_async(policy_service.get_policy_variables(policy_id.strip()))
            
            logger.info(f"WebUI: Document added successfully: {len(policy.documents)} documents, {len(rules)} rules, {len(variables)} variables")
            
            return f"""✅ 文档添加成功！

**策略文档数**: {len(policy.documents)}
**提取的规则数**: {len(rules)}
**提取的变量数**: {len(variables)}

请在"策略详情"中查看提取的规则和变量。"""
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error adding document: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}"
    
    def update_document(policy_id: str, document_id: str, content: str) -> str:
        """Update a document."""
        logger.info(f"WebUI: Updating document: policy_id={policy_id}, document_id={document_id}")
        if not policy_id.strip() or not document_id.strip():
            return "❌ 错误: 请输入策略ID和文档ID。"
        if not content.strip():
            return "❌ 错误: 文档内容不能为空。"
        
        try:
            policy = run_async(policy_service.update_document(
                policy_id.strip(),
                document_id.strip(),
                content,
            ))
            logger.info(f"WebUI: Document updated successfully")
            return f"✅ 文档更新成功！规则和变量已重新提取。"
        except PolicyServiceError as e:
            logger.error(f"WebUI: PolicyServiceError: {e.error_code} - {e.message}")
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error updating document: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}"
    
    # ==========================================================================
    # Validation Functions
    # ==========================================================================
    
    def validate_single(
        policy_id: str,
        answer: str,
        timeout_ms: int,
        confidence_threshold: float,
        include_debug: bool,
    ) -> str:
        """Validate a single answer."""
        logger.info(f"WebUI: Validating single answer: policy_id={policy_id}, answer_length={len(answer)}, timeout={timeout_ms}ms")
        if not policy_id.strip():
            return "❌ 错误: 请输入策略ID。"
        if not answer.strip():
            return "❌ 错误: 回答内容不能为空。"
        
        try:
            # Set correlation ID for request tracing
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting validation with correlation_id={correlation_id}")
            
            request = ValidateRequest(
                policy_id=policy_id.strip(),
                answer=answer,
                options=ValidationOptions(
                    timeout_ms=timeout_ms,
                    confidence_threshold=confidence_threshold,
                    include_debug_info=include_debug,
                ),
            )
            result = run_async(validation_service.validate(request))
            logger.info(f"WebUI: Validation completed: status={result.status.value}, time={result.execution_time_ms}ms")
            
            clear_correlation_id()
            return format_validation_result(result)
        except ValidationServiceError as e:
            logger.error(f"WebUI: ValidationServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error validating: {e}", exc_info=True)
            clear_correlation_id()
            return f"❌ 错误: {str(e)}"
    
    def validate_batch(
        policy_id: str,
        answers_text: str,
        timeout_ms: int,
        confidence_threshold: float,
        max_concurrency: int,
    ) -> str:
        """Validate multiple answers in batch."""
        logger.info(f"WebUI: Batch validating: policy_id={policy_id}, concurrency={max_concurrency}")
        if not policy_id.strip():
            return "❌ 错误: 请输入策略ID。"
        if not answers_text.strip():
            return "❌ 错误: 回答内容不能为空。"
        
        # Split answers by double newline or numbered list
        answers = [a.strip() for a in answers_text.split("\n\n") if a.strip()]
        if len(answers) == 1:
            # Try splitting by single newline
            answers = [a.strip() for a in answers_text.split("\n") if a.strip()]
        
        logger.info(f"WebUI: Parsed {len(answers)} answers for batch validation")
        
        if not answers:
            return "❌ 错误: 无法解析回答列表。请用空行分隔多个回答。"
        
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting batch validation with correlation_id={correlation_id}")
            
            request = BatchValidateRequest(
                policy_id=policy_id.strip(),
                answers=answers,
                options=BatchValidationOptions(
                    timeout_ms=timeout_ms,
                    confidence_threshold=confidence_threshold,
                    max_concurrency=max_concurrency,
                ),
            )
            result = run_async(validation_service.batch_validate(request))
            logger.info(f"WebUI: Batch validation completed: total={result.summary.total}, valid={result.summary.valid}, invalid={result.summary.invalid}")
            
            clear_correlation_id()
            
            lines = [
                f"# 📊 批量验证结果",
                f"",
                f"## 汇总统计",
                f"",
                f"| 指标 | 数值 |",
                f"|------|------|",
                f"| 总数 | {result.summary.total} |",
                f"| ✅ 有效 | {result.summary.valid} |",
                f"| ❌ 无效 | {result.summary.invalid} |",
                f"| ❓ 未知 | {result.summary.unknown} |",
                f"| 💥 失败 | {result.summary.failed} |",
                f"| ⏱️ 总耗时 | {result.summary.total_time_ms}ms |",
                f"| 📈 平均耗时 | {result.summary.total_time_ms / len(answers):.1f}ms/条 |",
                f"",
                f"## 详细结果",
            ]
            
            for i, r in enumerate(result.results, 1):
                status_emoji = {"VALID": "✅", "INVALID": "❌"}.get(r.status.value, "❓")
                lines.append(f"")
                lines.append(f"### {i}. {status_emoji} {r.status.value}")
                lines.append(f"- **回答**: {r.original_answer[:100]}{'...' if len(r.original_answer) > 100 else ''}")
                lines.append(f"- **说明**: {r.explanation}")
                if r.violated_rules:
                    lines.append(f"- **违规规则**: {len(r.violated_rules)} 条")
            
            return "\n".join(lines)
        except ValidationServiceError as e:
            logger.error(f"WebUI: ValidationServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error batch validating: {e}", exc_info=True)
            clear_correlation_id()
            return f"❌ 错误: {str(e)}"
    
    # ==========================================================================
    # Test Management Functions
    # ==========================================================================
    
    def list_test_cases(policy_id: str) -> Tuple[str, List[List[str]]]:
        """List test cases for a policy."""
        logger.info(f"WebUI: Listing test cases: policy_id={policy_id}")
        if not policy_id.strip():
            return "请输入策略ID。", []
        
        try:
            test_cases = run_async(test_service.get_test_cases(policy_id.strip()))
            logger.info(f"WebUI: Found {len(test_cases)} test cases")
            
            if not test_cases:
                return "📭 没有找到测试用例。", []
            
            table_data = []
            for tc in test_cases:
                table_data.append([
                    tc.id,
                    tc.name,
                    tc.expected_status.value,
                    tc.query[:50] + "..." if len(tc.query) > 50 else tc.query,
                    str(tc.created_at)[:19],
                ])
            
            return f"✅ 找到 {len(test_cases)} 个测试用例。", table_data
        except Exception as e:
            logger.error(f"WebUI: Error listing test cases: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}", []
    
    def create_test_case(
        policy_id: str,
        name: str,
        query: str,
        content: str,
        expected_status: str,
        confidence_threshold: float,
        description: str,
    ) -> Tuple[str, List[List[str]]]:
        """Create a new test case."""
        logger.info(f"WebUI: Creating test case: policy_id={policy_id}, name={name}, expected_status={expected_status}")
        if not policy_id.strip() or not name.strip() or not content.strip():
            return "❌ 错误: 请填写必填字段（策略ID、名称、回答内容）。", []
        
        try:
            status_map = {
                "VALID": ValidationStatus.VALID,
                "INVALID": ValidationStatus.INVALID,
                "SATISFIABLE": ValidationStatus.SATISFIABLE,
                "NO_TRANSLATIONS": ValidationStatus.NO_TRANSLATIONS,
            }
            expected = status_map.get(expected_status, ValidationStatus.VALID)
            
            test_case = run_async(test_service.create_test_case(
                policy_id=policy_id.strip(),
                name=name.strip(),
                query=query.strip() or "测试查询",
                content=content,
                expected_status=expected,
                confidence_threshold=confidence_threshold,
                description=description.strip() or None,
            ))
            logger.info(f"WebUI: Test case created: id={test_case.id}")
            
            # Refresh test case list
            _, table_data = list_test_cases(policy_id)
            return f"✅ 测试用例创建成功！\n\n**ID**: `{test_case.id}`", table_data
        except TestServiceError as e:
            logger.error(f"WebUI: TestServiceError: {e.error_code} - {e.message}")
            return f"❌ 错误 [{e.error_code}]: {e.message}", []
        except Exception as e:
            logger.error(f"WebUI: Error creating test case: {e}", exc_info=True)
            return f"❌ 错误: {str(e)}", []
    
    def run_single_test(test_case_id: str) -> str:
        """Run a single test case."""
        logger.info(f"WebUI: Running single test: test_case_id={test_case_id}")
        if not test_case_id.strip():
            return "❌ 错误: 请输入测试用例ID。"
        
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting test with correlation_id={correlation_id}")
            
            result = run_async(test_service.run_test(test_case_id.strip()))
            logger.info(f"WebUI: Test completed: passed={result.passed}")
            
            clear_correlation_id()
            return format_test_result(result)
        except TestServiceError as e:
            logger.error(f"WebUI: TestServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error running test: {e}", exc_info=True)
            clear_correlation_id()
            return f"❌ 错误: {str(e)}"
    
    def run_all_tests(policy_id: str) -> str:
        """Run all tests for a policy."""
        logger.info(f"WebUI: Running all tests: policy_id={policy_id}")
        if not policy_id.strip():
            return "❌ 错误: 请输入策略ID。"
        
        try:
            correlation_id = set_correlation_id()
            logger.info(f"WebUI: Starting test suite with correlation_id={correlation_id}")
            
            result = run_async(test_service.run_all_tests(policy_id.strip()))
            logger.info(f"WebUI: Test suite completed: total={result.total_tests}, passed={result.passed}, failed={result.failed}")
            
            clear_correlation_id()
            
            pass_rate = (result.passed / result.total_tests * 100) if result.total_tests > 0 else 0
            overall_emoji = "✅" if result.failed == 0 else "⚠️" if pass_rate >= 50 else "❌"
            
            lines = [
                f"# {overall_emoji} 测试套件结果",
                f"",
                f"## 汇总",
                f"",
                f"| 指标 | 数值 |",
                f"|------|------|",
                f"| **策略ID** | `{result.policy_id}` |",
                f"| **总测试数** | {result.total_tests} |",
                f"| **✅ 通过** | {result.passed} |",
                f"| **❌ 失败** | {result.failed} |",
                f"| **通过率** | {pass_rate:.1f}% |",
                f"| **执行时间** | {result.execution_time_ms}ms |",
                f"",
                f"## 详细结果",
            ]
            
            for r in result.results:
                status_emoji = "✅" if r.passed else "❌"
                lines.append(f"")
                lines.append(f"### {status_emoji} {r.test_case_id[:8]}...")
                lines.append(f"- **预期**: {r.expected_status.value}")
                lines.append(f"- **实际**: {r.actual_status.value}")
                if r.diff_explanation:
                    lines.append(f"- **差异**: {r.diff_explanation[:200]}...")
            
            return "\n".join(lines)
        except TestServiceError as e:
            logger.error(f"WebUI: TestServiceError: {e.error_code} - {e.message}")
            clear_correlation_id()
            return f"❌ 错误 [{e.error_code}]: {e.message}"
        except Exception as e:
            logger.error(f"WebUI: Error running all tests: {e}", exc_info=True)
            clear_correlation_id()
            return f"❌ 错误: {str(e)}"
    
    # ==========================================================================
    # Logs Functions
    # ==========================================================================
    
    def get_logs(level_filter: str, logger_filter: str, limit: int) -> str:
        """Get system logs with filtering."""
        return ui_log_handler.get_logs(level_filter, logger_filter, limit)
    
    def get_log_stats() -> str:
        """Get log statistics."""
        stats = ui_log_handler.get_log_stats()
        total = sum(stats.values())
        lines = [
            "## 📊 日志统计",
            "",
            f"**总日志数**: {total}",
            "",
            "| 级别 | 数量 | 占比 |",
            "|------|------|------|",
        ]
        for level, count in stats.items():
            pct = (count / total * 100) if total > 0 else 0
            emoji = {"DEBUG": "🔍", "INFO": "ℹ️", "WARNING": "⚠️", "ERROR": "❌", "CRITICAL": "💥"}.get(level, "")
            lines.append(f"| {emoji} {level} | {count} | {pct:.1f}% |")
        return "\n".join(lines)
    
    def clear_logs() -> Tuple[str, str]:
        """Clear all logs."""
        ui_log_handler.logs.clear()
        logger.info("WebUI: Logs cleared by user")
        return "✅ 日志已清空。", get_log_stats()

    # ==========================================================================
    # Build Gradio Interface
    # ==========================================================================
    
    with gr.Blocks(
        title="SMT Guardrails",
        theme=gr.themes.Soft(),
        css="""
        .log-output {
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 11px;
            white-space: pre-wrap;
            background-color: #1a1a2e;
            color: #eee;
            padding: 12px;
            border-radius: 8px;
            max-height: 600px;
            overflow-y: auto;
            line-height: 1.4;
        }
        .log-output .DEBUG { color: #888; }
        .log-output .INFO { color: #4fc3f7; }
        .log-output .WARNING { color: #ffb74d; }
        .log-output .ERROR { color: #ef5350; }
        .log-output .CRITICAL { color: #ff1744; font-weight: bold; }
        .stat-card {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border-radius: 10px;
            padding: 15px;
            color: white;
        }
        """
    ) as app:
        gr.Markdown("""
        # 🛡️ SMT Guardrails
        
        基于 SMT 求解器的规则验证系统，用于验证 LLM 生成的回答是否符合预定义的策略规则。
        
        **功能**: 策略管理 | 文档解析 | 规则验证 | 测试管理 | 系统日志
        """)
        
        with gr.Tabs():
            # ==================================================================
            # Policy Management Tab
            # ==================================================================
            with gr.TabItem("📋 策略管理"):
                with gr.Row():
                    with gr.Column(scale=1):
                        gr.Markdown("### ➕ 创建策略")
                        policy_name_input = gr.Textbox(label="策略名称", placeholder="例如: 员工休假政策")
                        policy_desc_input = gr.Textbox(label="描述 (可选)", placeholder="策略的详细描述", lines=2)
                        create_policy_btn = gr.Button("创建策略", variant="primary")
                        
                        gr.Markdown("### 🗑️ 删除策略")
                        delete_policy_id_input = gr.Textbox(label="策略ID", placeholder="输入要删除的策略ID")
                        delete_policy_btn = gr.Button("删除策略", variant="stop")
                    
                    with gr.Column(scale=2):
                        gr.Markdown("### 📋 策略列表")
                        policy_status = gr.Markdown()
                        policy_table = gr.Dataframe(
                            headers=["ID", "名称", "描述", "文档数", "创建时间"],
                            datatype=["str", "str", "str", "str", "str"],
                            interactive=False,
                            wrap=True,
                        )
                        refresh_policies_btn = gr.Button("🔄 刷新列表")
                
                gr.Markdown("---")
                gr.Markdown("### 🔍 策略详情")
                with gr.Row():
                    policy_detail_id = gr.Textbox(label="策略ID", placeholder="输入策略ID查看详情", scale=3)
                    get_policy_detail_btn = gr.Button("查看详情", scale=1)
                policy_detail_output = gr.Markdown()
                
                # Event handlers
                create_policy_btn.click(create_policy, inputs=[policy_name_input, policy_desc_input], outputs=[policy_status, policy_table])
                delete_policy_btn.click(delete_policy, inputs=[delete_policy_id_input], outputs=[policy_status, policy_table])
                refresh_policies_btn.click(list_policies, outputs=[policy_status, policy_table])
                get_policy_detail_btn.click(get_policy_details, inputs=[policy_detail_id], outputs=[policy_detail_output])
            
            # ==================================================================
            # Document Management Tab
            # ==================================================================
            with gr.TabItem("📄 文档管理"):
                gr.Markdown("""
                ### 📝 添加规则文档
                
                上传包含规则和变量定义的文档。支持 `.txt` 和 `.md` 格式。
                
                **规则示例**:
                - `只有正式员工才能享受10天以上的休假。`
                - `如果员工年龄大于60则必须退休。`
                
                **变量定义示例**:
                - `employee_type: 员工类型，枚举值包括：正式员工、临时员工`
                - `vacation_days: 休假天数，整数类型`
                """)
                
                with gr.Row():
                    doc_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID", scale=2)
                    doc_filename = gr.Textbox(label="文件名", placeholder="例如: rules.txt 或 policy.md", scale=2)
                doc_content = gr.Textbox(
                    label="文档内容",
                    placeholder="""# 员工休假规则

只有正式员工才能享受10天以上的休假。
如果员工年龄大于60则必须退休。

## 变量定义

employee_type: 员工类型，枚举值包括：正式员工、临时员工
vacation_days: 休假天数，整数类型
employee_age: 员工年龄，整数类型""",
                    lines=15,
                )
                add_doc_btn = gr.Button("➕ 添加文档", variant="primary")
                add_doc_status = gr.Markdown()
                
                gr.Markdown("---")
                gr.Markdown("### ✏️ 更新文档")
                with gr.Row():
                    update_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID")
                    update_doc_id = gr.Textbox(label="文档ID", placeholder="输入文档ID")
                update_doc_content = gr.Textbox(label="新文档内容", placeholder="输入新的文档内容", lines=10)
                update_doc_btn = gr.Button("✏️ 更新文档", variant="primary")
                update_doc_status = gr.Markdown()
                
                # Event handlers
                add_doc_btn.click(add_document, inputs=[doc_policy_id, doc_filename, doc_content], outputs=[add_doc_status])
                update_doc_btn.click(update_document, inputs=[update_policy_id, update_doc_id, update_doc_content], outputs=[update_doc_status])
            
            # ==================================================================
            # Validation Tab
            # ==================================================================
            with gr.TabItem("✅ 验证"):
                with gr.Tabs():
                    with gr.TabItem("🔍 单个验证"):
                        gr.Markdown("### 验证单个 LLM 回答")
                        val_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID")
                        val_answer = gr.Textbox(
                            label="LLM 回答",
                            placeholder="输入要验证的 LLM 回答，例如：该员工是正式员工，可以享受15天的休假。",
                            lines=5,
                        )
                        with gr.Row():
                            val_timeout = gr.Slider(label="超时时间 (ms)", minimum=1000, maximum=60000, value=30000, step=1000)
                            val_confidence = gr.Slider(label="置信度阈值", minimum=0.0, maximum=1.0, value=0.8, step=0.05)
                            val_debug = gr.Checkbox(label="包含调试信息", value=False)
                        validate_btn = gr.Button("🔍 验证", variant="primary")
                        val_result = gr.Markdown()
                        
                        validate_btn.click(
                            validate_single,
                            inputs=[val_policy_id, val_answer, val_timeout, val_confidence, val_debug],
                            outputs=[val_result],
                        )
                    
                    with gr.TabItem("📊 批量验证"):
                        gr.Markdown("### 批量验证多个 LLM 回答")
                        gr.Markdown("_用空行分隔多个回答_")
                        batch_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID")
                        batch_answers = gr.Textbox(
                            label="LLM 回答列表",
                            placeholder="""该员工是正式员工，可以享受15天的休假。

该员工是临时员工，可以享受5天的休假。

该员工是临时员工，可以享受20天的休假。""",
                            lines=12,
                        )
                        with gr.Row():
                            batch_timeout = gr.Slider(label="超时时间 (ms)", minimum=1000, maximum=60000, value=30000, step=1000)
                            batch_confidence = gr.Slider(label="置信度阈值", minimum=0.0, maximum=1.0, value=0.8, step=0.05)
                            batch_concurrency = gr.Slider(label="最大并发数", minimum=1, maximum=20, value=5, step=1)
                        batch_validate_btn = gr.Button("📊 批量验证", variant="primary")
                        batch_result = gr.Markdown()
                        
                        batch_validate_btn.click(
                            validate_batch,
                            inputs=[batch_policy_id, batch_answers, batch_timeout, batch_confidence, batch_concurrency],
                            outputs=[batch_result],
                        )
            
            # ==================================================================
            # Test Management Tab
            # ==================================================================
            with gr.TabItem("🧪 测试管理"):
                with gr.Row():
                    with gr.Column(scale=1):
                        gr.Markdown("### ➕ 创建测试用例")
                        test_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID")
                        test_name = gr.Textbox(label="测试名称", placeholder="例如: 正式员工休假验证")
                        test_query = gr.Textbox(label="查询问题", placeholder="例如: 正式员工可以休多少天假？")
                        test_content = gr.Textbox(
                            label="LLM 回答",
                            placeholder="输入要测试的 LLM 回答",
                            lines=3,
                        )
                        test_expected = gr.Dropdown(
                            label="预期状态",
                            choices=["VALID", "INVALID", "SATISFIABLE", "NO_TRANSLATIONS"],
                            value="VALID",
                        )
                        test_confidence = gr.Slider(label="置信度阈值", minimum=0.0, maximum=1.0, value=0.8, step=0.05)
                        test_desc = gr.Textbox(label="描述 (可选)", placeholder="测试用例的描述")
                        create_test_btn = gr.Button("➕ 创建测试用例", variant="primary")
                    
                    with gr.Column(scale=2):
                        gr.Markdown("### 📋 测试用例列表")
                        test_list_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID查看测试用例")
                        refresh_tests_btn = gr.Button("🔄 刷新列表")
                        test_status = gr.Markdown()
                        test_table = gr.Dataframe(
                            headers=["ID", "名称", "预期状态", "查询", "创建时间"],
                            datatype=["str", "str", "str", "str", "str"],
                            interactive=False,
                            wrap=True,
                        )
                
                gr.Markdown("---")
                gr.Markdown("### ▶️ 运行测试")
                with gr.Row():
                    with gr.Column():
                        run_test_id = gr.Textbox(label="测试用例ID", placeholder="输入测试用例ID")
                        run_single_test_btn = gr.Button("▶️ 运行单个测试", variant="primary")
                    with gr.Column():
                        run_all_policy_id = gr.Textbox(label="策略ID", placeholder="输入策略ID运行所有测试")
                        run_all_tests_btn = gr.Button("▶️ 运行所有测试", variant="primary")
                test_result_output = gr.Markdown()
                
                # Event handlers
                create_test_btn.click(
                    create_test_case,
                    inputs=[test_policy_id, test_name, test_query, test_content, test_expected, test_confidence, test_desc],
                    outputs=[test_status, test_table],
                )
                refresh_tests_btn.click(list_test_cases, inputs=[test_list_policy_id], outputs=[test_status, test_table])
                run_single_test_btn.click(run_single_test, inputs=[run_test_id], outputs=[test_result_output])
                run_all_tests_btn.click(run_all_tests, inputs=[run_all_policy_id], outputs=[test_result_output])
            
            # ==================================================================
            # Logs Tab
            # ==================================================================
            with gr.TabItem("📊 系统日志"):
                gr.Markdown("### 🔍 系统运行日志")
                gr.Markdown("_实时查看系统运行日志，支持按级别和模块过滤_")
                
                with gr.Row():
                    with gr.Column(scale=3):
                        with gr.Row():
                            log_level_filter = gr.Dropdown(
                                label="日志级别",
                                choices=["ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                                value="ALL",
                            )
                            log_logger_filter = gr.Textbox(
                                label="模块过滤",
                                placeholder="输入模块名称过滤，如: validation, policy",
                            )
                            log_limit = gr.Slider(label="显示条数", minimum=10, maximum=1000, value=200, step=10)
                        with gr.Row():
                            refresh_logs_btn = gr.Button("🔄 刷新日志", variant="primary")
                            clear_logs_btn = gr.Button("🗑️ 清空日志", variant="stop")
                    
                    with gr.Column(scale=1):
                        log_stats_output = gr.Markdown()
                
                logs_output = gr.Textbox(
                    label="日志内容",
                    lines=30,
                    max_lines=35,
                    interactive=False,
                    elem_classes=["log-output"],
                )
                
                refresh_logs_btn.click(get_logs, inputs=[log_level_filter, log_logger_filter, log_limit], outputs=[logs_output])
                refresh_logs_btn.click(get_log_stats, outputs=[log_stats_output])
                clear_logs_btn.click(clear_logs, outputs=[logs_output, log_stats_output])
        
        # Load initial data
        app.load(list_policies, outputs=[policy_status, policy_table])
        app.load(get_log_stats, outputs=[log_stats_output])
    
    logger.info("WebUI application created successfully")
    return app


def launch_webui(
    policy_store: Optional[PolicyStore] = None,
    test_case_store: Optional[TestCaseStore] = None,
    host: str = "0.0.0.0",
    port: int = 7860,
    share: bool = False,
) -> None:
    """
    Launch the WebUI application.
    
    Args:
        policy_store: Optional PolicyStore instance
        test_case_store: Optional TestCaseStore instance
        host: Host to bind to
        port: Port to listen on
        share: Whether to create a public share link
    """
    logger.info(f"Launching WebUI on {host}:{port}")
    app = create_webui(policy_store, test_case_store)
    app.launch(
        server_name=host,
        server_port=port,
        share=share,
    )


if __name__ == "__main__":
    launch_webui()
