"""
TestCaseStore - 测试用例存储

This module implements the TestCaseStore class for managing test cases
with JSON file persistence.

Requirements:
- 9.1: WHEN 用户为策略创建Test_Case THEN 系统 SHALL 存储测试用例的输入问题和预期回答
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from src.core.models import TestCase, ValidationStatus


class TestCaseStore:
    """
    Test case storage with JSON file persistence.
    
    Test cases are stored in the policy's tests/ directory:
    data/policies/{policyId}/tests/{testId}.json
    """

    def __init__(self, data_dir: str = "data"):
        """
        Initialize TestCaseStore with data directory.
        
        Args:
            data_dir: Base directory for data storage
        """
        self.data_dir = Path(data_dir)
        self.policies_dir = self.data_dir / "policies"

    def _get_policy_dir(self, policy_id: str) -> Path:
        """Get the directory path for a policy."""
        return self.policies_dir / policy_id

    def _get_tests_dir(self, policy_id: str) -> Path:
        """Get the tests directory for a policy."""
        return self._get_policy_dir(policy_id) / "tests"

    def _generate_id(self) -> str:
        """Generate a unique ID."""
        return str(uuid.uuid4())

    def _serialize_datetime(self, dt: datetime) -> str:
        """Serialize datetime to ISO format string."""
        return dt.isoformat()

    def _deserialize_datetime(self, dt_str: str) -> datetime:
        """Deserialize ISO format string to datetime."""
        return datetime.fromisoformat(dt_str)

    def _read_json(self, path: Path) -> dict:
        """Read JSON file and return dict."""
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write_json(self, path: Path, data: dict) -> None:
        """Write dict to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    def _policy_exists(self, policy_id: str) -> bool:
        """Check if a policy exists."""
        policy_path = self._get_policy_dir(policy_id) / "policy.json"
        return policy_path.exists()

    def _find_test_case_path(self, test_case_id: str) -> Optional[tuple[Path, str]]:
        """
        Find the path to a test case file and its policy ID.
        
        Args:
            test_case_id: Test case ID
            
        Returns:
            Tuple of (file path, policy_id) or None if not found
        """
        if not self.policies_dir.exists():
            return None
        
        for policy_dir in self.policies_dir.iterdir():
            if policy_dir.is_dir():
                test_path = policy_dir / "tests" / f"{test_case_id}.json"
                if test_path.exists():
                    return test_path, policy_dir.name
        
        return None

    # =========================================================================
    # Test Case CRUD Operations (Requirement 9.1)
    # =========================================================================

    async def create_test_case(
        self,
        policy_id: str,
        name: str,
        query: str,
        content: str,
        expected_status: ValidationStatus,
        confidence_threshold: float = 0.8,
        description: Optional[str] = None,
    ) -> TestCase:
        """
        Create a new test case.
        
        Requirement 9.1: WHEN 用户为策略创建Test_Case 
        THEN 系统 SHALL 存储测试用例的输入问题和预期回答
        
        Args:
            policy_id: Policy ID
            name: Test case name
            query: User question (input)
            content: Expected response (LLM answer)
            expected_status: Expected validation status
            confidence_threshold: Confidence threshold for validation
            description: Optional description
            
        Returns:
            Created TestCase object
            
        Raises:
            ValueError: If policy not found
        """
        if not self._policy_exists(policy_id):
            raise ValueError(f"Policy not found: {policy_id}")
        
        test_case_id = self._generate_id()
        now = datetime.now()
        
        test_case = TestCase(
            id=test_case_id,
            policy_id=policy_id,
            name=name,
            query=query,
            content=content,
            expected_status=expected_status,
            confidence_threshold=confidence_threshold,
            description=description,
            created_at=now,
        )
        
        # Ensure tests directory exists
        tests_dir = self._get_tests_dir(policy_id)
        tests_dir.mkdir(parents=True, exist_ok=True)
        
        # Save test case
        test_path = tests_dir / f"{test_case_id}.json"
        self._write_json(test_path, test_case.model_dump())
        
        return test_case

    async def get_test_case(self, test_case_id: str) -> Optional[TestCase]:
        """
        Get a test case by ID.
        
        Args:
            test_case_id: Test case ID
            
        Returns:
            TestCase object or None if not found
        """
        result = self._find_test_case_path(test_case_id)
        if result is None:
            return None
        
        test_path, _ = result
        data = self._read_json(test_path)
        return TestCase(**data)

    async def get_test_cases_by_policy(self, policy_id: str) -> List[TestCase]:
        """
        Get all test cases for a policy.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            List of TestCase objects
        """
        test_cases = []
        tests_dir = self._get_tests_dir(policy_id)
        
        if not tests_dir.exists():
            return test_cases
        
        for test_file in tests_dir.glob("*.json"):
            data = self._read_json(test_file)
            test_cases.append(TestCase(**data))
        
        return test_cases

    async def update_test_case(
        self,
        test_case_id: str,
        name: Optional[str] = None,
        query: Optional[str] = None,
        content: Optional[str] = None,
        expected_status: Optional[ValidationStatus] = None,
        confidence_threshold: Optional[float] = None,
        description: Optional[str] = None,
    ) -> TestCase:
        """
        Update a test case.
        
        Args:
            test_case_id: Test case ID
            name: New name (optional)
            query: New query (optional)
            content: New content (optional)
            expected_status: New expected status (optional)
            confidence_threshold: New confidence threshold (optional)
            description: New description (optional)
            
        Returns:
            Updated TestCase object
            
        Raises:
            ValueError: If test case not found
        """
        result = self._find_test_case_path(test_case_id)
        if result is None:
            raise ValueError(f"Test case not found: {test_case_id}")
        
        test_path, _ = result
        data = self._read_json(test_path)
        test_case = TestCase(**data)
        
        # Apply updates
        if name is not None:
            test_case.name = name
        if query is not None:
            test_case.query = query
        if content is not None:
            test_case.content = content
        if expected_status is not None:
            test_case.expected_status = expected_status
        if confidence_threshold is not None:
            test_case.confidence_threshold = confidence_threshold
        if description is not None:
            test_case.description = description
        
        # Save updated test case
        self._write_json(test_path, test_case.model_dump())
        
        return test_case

    async def delete_test_case(self, test_case_id: str) -> None:
        """
        Delete a test case.
        
        Args:
            test_case_id: Test case ID
            
        Raises:
            ValueError: If test case not found
        """
        result = self._find_test_case_path(test_case_id)
        if result is None:
            raise ValueError(f"Test case not found: {test_case_id}")
        
        test_path, _ = result
        test_path.unlink()

    async def delete_test_cases_by_policy(self, policy_id: str) -> None:
        """
        Delete all test cases for a policy.
        
        Args:
            policy_id: Policy ID
        """
        tests_dir = self._get_tests_dir(policy_id)
        
        if not tests_dir.exists():
            return
        
        for test_file in tests_dir.glob("*.json"):
            test_file.unlink()
