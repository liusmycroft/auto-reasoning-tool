"""
Seed Data Generator for SMT Guardrails.

Creates a sample HR policy with document, rules, variables, and test cases
by calling the system's actual service APIs (not hardcoded data).
"""

import asyncio
import logging
from pathlib import Path

from src.core.models import (
    AddDocumentRequest,
    CreatePolicyRequest,
    ValidationStatus,
)
from src.services.policy_service import PolicyService
from src.services.test_service import TestService
from src.storage.policy_store import PolicyStore
from src.storage.test_case_store import TestCaseStore

logger = logging.getLogger(__name__)

SEED_POLICY_NAME = "星辰科技人力资源管理准则（示例）"
SEED_DOCUMENT_FILE = Path(__file__).parent.parent.parent / "data" / "seed_hr_policy.txt"


# Test cases: (name, query, content/answer, expected_status, description)
SEED_TEST_CASES = [
    (
        "正式员工年假-合规",
        "正式员工张三工作了3年，他今年有多少天带薪年假？",
        "张三是正式员工，工作年限为3年，他每年享受8天带薪年假。",
        ValidationStatus.VALID,
        "正式员工基础5天+每年多1天×3年=8天，符合第十五条规定",
    ),
    (
        "试用期员工年假-合规",
        "试用期员工李四有多少天年假？",
        "李四是试用期员工，不是正式员工，他每年有3天带薪年假。",
        ValidationStatus.VALID,
        "试用期员工只有3天年假，符合第四条规定",
    ),
    (
        "退休年龄-合规",
        "员工王五今年60岁了，他需要退休吗？",
        "王五的年龄大于等于60岁，他必须退休。",
        ValidationStatus.VALID,
        "年龄>=60必须退休，符合第三十条规定",
    ),
    (
        "试用期通过-合规",
        "员工赵六试用期考核得了85分，他能转正吗？",
        "赵六的试用期考核分数大于等于80分，试用期通过，可以转为正式员工。",
        ValidationStatus.VALID,
        "考核>=80通过试用期，符合第二条和第三条规定",
    ),
    (
        "试用期不通过-合规",
        "员工钱七试用期考核得了55分，结果如何？",
        "钱七的试用期考核分数小于60分，试用期不通过。",
        ValidationStatus.VALID,
        "考核<60不通过，符合第二条规定",
    ),
    (
        "绩效等级A-合规",
        "员工孙八年度绩效分数为92分，他的绩效等级是什么？",
        "孙八的年度绩效分数大于等于90分，绩效等级为A，可以获得年终奖金系数2倍。",
        ValidationStatus.VALID,
        "绩效>=90为A级，奖金2倍，符合第二十六条和第二十七条",
    ),
    (
        "管理岗位要求-违规",
        "3级员工周九能担任管理岗位吗？",
        "周九的职级为3级，他可以担任管理岗位。",
        ValidationStatus.INVALID,
        "职级<5不能担任管理岗位，违反第九条规定",
    ),
    (
        "高薪要求-违规",
        "2级正式员工的月薪可以是多少？",
        "该员工是正式员工，职级为2级，基本月薪为5000元。",
        ValidationStatus.INVALID,
        "正式员工月薪不低于8000元，5000元违反第十二条规定",
    ),
    (
        "连续旷工-合规",
        "员工吴十连续旷工6天会怎样？",
        "吴十连续旷工天数超过5天，视为自动离职。",
        ValidationStatus.VALID,
        "连续旷工>5天自动离职，符合第二十二条规定",
    ),
    (
        "培训时长-合规",
        "正式员工每年需要多少培训时长？",
        "正式员工每年享受不少于24小时的职业培训。培训时长为24小时。",
        ValidationStatus.VALID,
        "正式员工培训>=24小时，符合第三十四条规定",
    ),
    (
        "工龄津贴-合规",
        "工作了12年的员工能享受多少工龄津贴？",
        "该员工工作年限大于等于10年，每月享受1000元工龄津贴。",
        ValidationStatus.VALID,
        "工龄>=10年享受1000元/月工龄津贴，符合第三十八条规定",
    ),
    (
        "提前退休-合规",
        "员工工作了26年，今年52岁，能提前退休吗？",
        "该员工工作年限大于等于25年，年龄大于等于50岁，可以申请提前退休。",
        ValidationStatus.VALID,
        "工龄>=25且年龄>=50可提前退休，符合第三十一条规定",
    ),
]


async def check_seed_exists(policy_service: PolicyService) -> bool:
    """Check if seed data already exists."""
    policies = await policy_service.list_policies()
    return any(p.name == SEED_POLICY_NAME for p in policies)


async def generate_seed_data(
    policy_service: PolicyService,
    test_service: TestService,
) -> None:
    """
    Generate seed data by calling system APIs.
    
    1. Create policy via PolicyService.create_policy()
    2. Add document via PolicyService.add_document() (triggers rule/variable extraction)
    3. Create test cases via TestService.create_test_case()
    """
    # Check if seed data already exists
    if await check_seed_exists(policy_service):
        logger.info("Seed data already exists, skipping generation")
        return

    logger.info("=== Starting seed data generation ===")

    # Step 1: Read the seed document
    if not SEED_DOCUMENT_FILE.exists():
        logger.error(f"Seed document not found: {SEED_DOCUMENT_FILE}")
        return

    document_content = SEED_DOCUMENT_FILE.read_text(encoding="utf-8")
    logger.info(f"Seed document loaded: {len(document_content)} characters")

    # Step 2: Create policy via system API
    policy = await policy_service.create_policy(
        CreatePolicyRequest(
            name=SEED_POLICY_NAME,
            description="星辰科技有限公司人力资源管理准则示例策略，包含入职、晋升、薪资、考勤、绩效、离职、培训、津贴等8个章节共42条规定。",
        )
    )
    logger.info(f"Seed policy created: id={policy.id}")

    # Step 3: Add document via system API (this triggers rule/variable extraction)
    updated_policy = await policy_service.add_document(
        AddDocumentRequest(
            policy_id=policy.id,
            content=document_content,
            filename="星辰科技人力资源管理准则.txt",
            domain="hr",
            extraction_mode="regex_only",
        )
    )

    # Log extraction results
    rules = await policy_service.get_policy_rules(policy.id)
    variables = await policy_service.get_policy_variables(policy.id)
    logger.info(f"Document processed: {len(rules)} rules, {len(variables)} variables extracted")

    # Step 4: Create test cases via system API
    created_count = 0
    for name, query, content, expected_status, description in SEED_TEST_CASES:
        try:
            await test_service.create_test_case(
                policy_id=policy.id,
                name=name,
                query=query,
                content=content,
                expected_status=expected_status,
                description=description,
            )
            created_count += 1
        except Exception as e:
            logger.warning(f"Failed to create test case '{name}': {e}")

    logger.info(f"=== Seed data generation complete: {created_count} test cases created ===")
