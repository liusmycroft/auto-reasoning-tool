"""
LLM-based Rule and Variable Extractor for SMT Guardrails.

Uses Alibaba Cloud Bailian (DashScope-compatible OpenAI API) to extract
rules and variables from natural language documents.

Supports three extraction modes:
1. llm_only: Use LLM exclusively
2. regex_only: Use regex patterns only (domain-specific or default)
3. regex_then_llm: Use regex first, then pass results + document to LLM for refinement
"""

import json
import logging
import os
import re
import uuid
from enum import Enum
from typing import List, Optional, Tuple

from src.core.models import (
    ComparisonOperator,
    Conclusion,
    Condition,
    ExtractionWarning,
    ParsedDocument,
    Rule,
    RuleExtractionResult,
    RuleType,
    SourceLocation,
    Variable,
    VariableExtractionResult,
    VariableType,
)

logger = logging.getLogger(__name__)


class ExtractionMode(str, Enum):
    """Extraction mode for document processing."""
    REGEX_ONLY = "regex_only"
    LLM_ONLY = "llm_only"
    REGEX_THEN_LLM = "regex_then_llm"


# System prompt for LLM extraction
LLM_SYSTEM_PROMPT = """你是一个专业的规则提取助手。你的任务是从给定的文档中提取出结构化的规则和变量。

## 输出格式要求

请严格按照以下JSON格式输出，不要输出任何其他内容：

```json
{
  "variables": [
    {
      "name": "variable_name_in_english",
      "type": "BOOL|INT|NUMBER|ENUM",
      "description": "变量的中文描述"
    }
  ],
  "rules": [
    {
      "type": "conditional",
      "source_text": "原文句子",
      "condition": {
        "subject": "variable_name",
        "operator": "=|!=|>|<|>=|<=",
        "object": "value (bool/int/float/string)"
      },
      "conclusion": {
        "subject": "variable_name",
        "operator": "=|!=|>|<|>=|<=|null",
        "object": "value"
      }
    }
  ]
}
```

## 规则提取要求

1. 变量名必须是合法的英文标识符（小写字母、数字、下划线），能体现变量含义
2. 变量类型：BOOL用于是/否判断，INT用于整数，NUMBER用于小数，ENUM用于枚举
3. 规则类型：conditional（条件规则，有if-then结构）
4. 对于"如果A则B"的句子，A是condition，B是conclusion
5. 对于"只有A才能B"的句子，A是condition，B是conclusion
6. operator为null时表示conclusion是一个布尔赋值（设为true）
7. 确保所有规则中引用的变量都在variables列表中定义
8. 不要遗漏文档中的任何规则性语句"""


LLM_REFINE_PROMPT_TEMPLATE = """以下是通过正则表达式从文档中预提取的规则和变量（可能不完整或不准确）：

## 预提取的变量
{variables_json}

## 预提取的规则
{rules_json}

请基于以下原始文档内容，对预提取结果进行修正和补充：
1. 修正变量名使其更有意义
2. 修正变量类型
3. 补充遗漏的变量和规则
4. 删除错误的规则
5. 确保所有规则中引用的变量都在variables列表中

## 原始文档
{document_content}

请按照系统提示中的JSON格式输出完整的修正结果。"""


class LLMExtractorError(Exception):
    """Exception raised for LLM extractor errors."""
    pass


class LLMExtractor:
    """
    LLM-based extractor using Alibaba Cloud Bailian (DashScope API).

    Uses the OpenAI-compatible API endpoint provided by DashScope.
    """

    DEFAULT_MODEL = "qwen-plus"
    DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        """
        Initialize LLMExtractor.

        Args:
            api_key: DashScope API key. Falls back to DASHSCOPE_API_KEY env var.
            model: Model name. Defaults to 'qwen-plus'.
            base_url: API base URL. Defaults to DashScope compatible endpoint.
        """
        self._api_key = api_key or os.environ.get("DASHSCOPE_API_KEY", "")
        self._model = model or os.environ.get("DASHSCOPE_MODEL", self.DEFAULT_MODEL)
        self._base_url = base_url or os.environ.get("DASHSCOPE_BASE_URL", self.DEFAULT_BASE_URL)

        if not self._api_key:
            logger.warning(
                "DASHSCOPE_API_KEY not set. LLM extraction will fail. "
                "Set the DASHSCOPE_API_KEY environment variable or pass api_key to constructor."
            )

    def _get_client(self):
        """Get OpenAI client for DashScope."""
        try:
            from openai import OpenAI
        except ImportError:
            raise LLMExtractorError(
                "openai package is required for LLM extraction. "
                "Install it with: pip install openai"
            )

        return OpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
        )

    def _call_llm(self, user_prompt: str) -> str:
        """Call the LLM API and return the response text."""
        if not self._api_key:
            raise LLMExtractorError(
                "DASHSCOPE_API_KEY not configured. "
                "Please set the DASHSCOPE_API_KEY environment variable."
            )

        client = self._get_client()

        try:
            logger.info(f"Calling LLM: model={self._model}, prompt_length={len(user_prompt)}")
            response = client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": LLM_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=8192,
            )
            result = response.choices[0].message.content
            logger.info(f"LLM response received: length={len(result)}")
            return result
        except Exception as e:
            logger.error(f"LLM API call failed: {e}")
            raise LLMExtractorError(f"LLM API call failed: {e}")

    def _parse_llm_response(
        self,
        response: str,
        document_id: str,
    ) -> Tuple[List[Variable], List[Rule]]:
        """Parse LLM JSON response into Variable and Rule objects."""
        # Extract JSON from response (handle markdown code blocks)
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", response, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_str = response.strip()

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            raise LLMExtractorError(f"LLM returned invalid JSON: {e}")

        variables = []
        rules = []

        # Parse variables
        for v in data.get("variables", []):
            var_type_str = v.get("type", "BOOL").upper()
            var_type = VariableType[var_type_str] if var_type_str in VariableType.__members__ else VariableType.BOOL
            variables.append(Variable(
                id=str(uuid.uuid4()),
                name=v["name"],
                type=var_type,
                description=v.get("description", v["name"]),
                enum_options=None,
                source_text=v.get("description", ""),
                source_location=SourceLocation(document_id=document_id, section_index=0, line_number=0),
                translation_hints=None,
            ))

        # Parse rules
        op_map = {
            "=": ComparisonOperator.EQ,
            "!=": ComparisonOperator.NE,
            ">": ComparisonOperator.GT,
            "<": ComparisonOperator.LT,
            ">=": ComparisonOperator.GE,
            "<=": ComparisonOperator.LE,
        }

        for r in data.get("rules", []):
            cond_data = r.get("condition")
            concl_data = r.get("conclusion")
            if not concl_data:
                continue

            condition = None
            if cond_data:
                cond_op = op_map.get(str(cond_data.get("operator", "=")), ComparisonOperator.EQ)
                cond_obj = cond_data.get("object", True)
                # Try to convert numeric strings
                if isinstance(cond_obj, str):
                    try:
                        cond_obj = int(cond_obj)
                    except ValueError:
                        try:
                            cond_obj = float(cond_obj)
                        except ValueError:
                            if cond_obj.lower() in ("true", "是"):
                                cond_obj = True
                            elif cond_obj.lower() in ("false", "否"):
                                cond_obj = False

                condition = Condition(
                    subject=cond_data["subject"],
                    predicate="value" if isinstance(cond_obj, (int, float)) else "is",
                    object=cond_obj,
                    operator=cond_op,
                )

            concl_op_str = concl_data.get("operator")
            concl_op = op_map.get(str(concl_op_str), None) if concl_op_str else None
            concl_obj = concl_data.get("object", True)
            if isinstance(concl_obj, str):
                try:
                    concl_obj = int(concl_obj)
                except ValueError:
                    try:
                        concl_obj = float(concl_obj)
                    except ValueError:
                        if concl_obj.lower() in ("true", "是"):
                            concl_obj = True
                        elif concl_obj.lower() in ("false", "否"):
                            concl_obj = False

            conclusion = Conclusion(
                subject=concl_data["subject"],
                predicate="value" if isinstance(concl_obj, (int, float)) else "is",
                object=concl_obj,
                operator=concl_op,
            )

            ref_vars = []
            if condition:
                ref_vars.append(condition.subject)
            ref_vars.append(conclusion.subject)

            rules.append(Rule(
                id=str(uuid.uuid4()),
                type=RuleType.CONDITIONAL if condition else RuleType.UNIVERSAL,
                condition=condition,
                conclusion=conclusion,
                source_text=r.get("source_text", ""),
                source_location=SourceLocation(document_id=document_id, section_index=0, line_number=0),
                referenced_variables=list(set(ref_vars)),
            ))

        return variables, rules

    def extract(
        self,
        document: ParsedDocument,
        regex_variables: Optional[List[Variable]] = None,
        regex_rules: Optional[List[Rule]] = None,
    ) -> Tuple[VariableExtractionResult, RuleExtractionResult]:
        """
        Extract variables and rules from a document using LLM.

        Args:
            document: Parsed document to extract from.
            regex_variables: Pre-extracted variables from regex (for regex_then_llm mode).
            regex_rules: Pre-extracted rules from regex (for regex_then_llm mode).

        Returns:
            Tuple of (VariableExtractionResult, RuleExtractionResult).
        """
        if regex_variables is not None and regex_rules is not None:
            # regex_then_llm mode: include pre-extracted results as reference
            vars_json = json.dumps(
                [{"name": v.name, "type": v.type.value, "description": v.description} for v in regex_variables],
                ensure_ascii=False, indent=2,
            )
            rules_json = json.dumps(
                [{"source_text": r.source_text, "type": r.type.value,
                  "condition": {"subject": r.condition.subject, "operator": r.condition.operator.value, "object": r.condition.object} if r.condition else None,
                  "conclusion": {"subject": r.conclusion.subject, "operator": r.conclusion.operator.value if r.conclusion.operator else None, "object": r.conclusion.object}}
                 for r in regex_rules],
                ensure_ascii=False, indent=2,
            )
            user_prompt = LLM_REFINE_PROMPT_TEMPLATE.format(
                variables_json=vars_json,
                rules_json=rules_json,
                document_content=document.content,
            )
        else:
            # llm_only mode: just send the document
            user_prompt = f"请从以下文档中提取所有规则和变量：\n\n{document.content}"

        response = self._call_llm(user_prompt)
        variables, rules = self._parse_llm_response(response, document.id)

        logger.info(f"LLM extraction complete: {len(variables)} variables, {len(rules)} rules")

        return (
            VariableExtractionResult(variables=variables, warnings=[]),
            RuleExtractionResult(rules=rules, warnings=[]),
        )
