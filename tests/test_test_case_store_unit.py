"""
Unit tests for TestCaseStore.

Tests the CRUD operations for test cases.
Validates: Requirement 9.1
"""

import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest

from src.core.models import ValidationStatus
from src.storage.policy_store import PolicyStore
from src.storage.test_case_store import TestCaseStore


def run_async(coro):
    """Helper to run async coroutines in sync context."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


@pytest.fixture
def temp_data_dir():
    """Create a temporary data directory for tests."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def policy_store(temp_data_dir):
    """Create a PolicyStore instance with temp directory."""
    return PolicyStore(data_dir=temp_data_dir)


@pytest.fixture
def test_case_store(temp_data_dir):
    """Create a TestCaseStore instance with temp directory."""
    return TestCaseStore(data_dir=temp_data_dir)


@pytest.fixture
def sample_policy(policy_store):
    """Create a sample policy for testing."""
    return run_async(
        policy_store.create_policy(name="Test Policy", description="A test policy")
    )


class TestCreateTestCaseUnit:
    """Tests for create_test_case method."""

    def test_create_test_case_success(self, test_case_store, sample_policy):
        """Test successful test case creation."""
        test_case = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Test Case 1",
                query="What is the employee's vacation days?",
                content="The employee has 15 vacation days.",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.8,
                description="Test for vacation days validation",
            )
        )

        assert test_case.id is not None
        assert test_case.policy_id == sample_policy.id
        assert test_case.name == "Test Case 1"
        assert test_case.query == "What is the employee's vacation days?"
        assert test_case.content == "The employee has 15 vacation days."
        assert test_case.expected_status == ValidationStatus.VALID
        assert test_case.confidence_threshold == 0.8
        assert test_case.description == "Test for vacation days validation"
        assert test_case.created_at is not None

    def test_create_test_case_minimal(self, test_case_store, sample_policy):
        """Test creating test case with minimal required fields."""
        test_case = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Minimal Test",
                query="Is this valid?",
                content="Yes, it is valid.",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.5,
            )
        )

        assert test_case.id is not None
        assert test_case.description is None
        assert test_case.confidence_threshold == 0.5

    def test_create_test_case_invalid_policy(self, test_case_store):
        """Test creating test case with non-existent policy."""
        with pytest.raises(ValueError, match="Policy not found"):
            run_async(
                test_case_store.create_test_case(
                    policy_id="non-existent-policy",
                    name="Test",
                    query="Query",
                    content="Content",
                    expected_status=ValidationStatus.VALID,
                    confidence_threshold=0.8,
                )
            )

    def test_create_test_case_persisted(self, test_case_store, sample_policy, temp_data_dir):
        """Test that created test case is persisted to disk."""
        test_case = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Persisted Test",
                query="Query",
                content="Content",
                expected_status=ValidationStatus.INVALID,
                confidence_threshold=0.8,
            )
        )

        # Verify file exists
        test_path = Path(temp_data_dir) / "policies" / sample_policy.id / "tests" / f"{test_case.id}.json"
        assert test_path.exists()


class TestGetTestCaseUnit:
    """Tests for get_test_case method."""

    def test_get_test_case_success(self, test_case_store, sample_policy):
        """Test retrieving an existing test case."""
        created = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Get Test",
                query="Query",
                content="Content",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.8,
            )
        )

        retrieved = run_async(
            test_case_store.get_test_case(created.id)
        )

        assert retrieved is not None
        assert retrieved.id == created.id
        assert retrieved.name == created.name
        assert retrieved.query == created.query
        assert retrieved.content == created.content
        assert retrieved.expected_status == created.expected_status

    def test_get_test_case_not_found(self, test_case_store):
        """Test retrieving non-existent test case returns None."""
        result = run_async(
            test_case_store.get_test_case("non-existent-id")
        )
        assert result is None


class TestGetTestCasesByPolicyUnit:
    """Tests for get_test_cases_by_policy method."""

    def test_get_test_cases_by_policy_success(self, test_case_store, sample_policy):
        """Test retrieving all test cases for a policy."""
        # Create multiple test cases
        for i in range(3):
            run_async(
                test_case_store.create_test_case(
                    policy_id=sample_policy.id,
                    name=f"Test Case {i}",
                    query=f"Query {i}",
                    content=f"Content {i}",
                    expected_status=ValidationStatus.VALID,
                    confidence_threshold=0.8,
                )
            )

        test_cases = run_async(
            test_case_store.get_test_cases_by_policy(sample_policy.id)
        )

        assert len(test_cases) == 3
        names = {tc.name for tc in test_cases}
        assert names == {"Test Case 0", "Test Case 1", "Test Case 2"}

    def test_get_test_cases_by_policy_empty(self, test_case_store, sample_policy):
        """Test retrieving test cases when none exist."""
        test_cases = run_async(
            test_case_store.get_test_cases_by_policy(sample_policy.id)
        )
        assert test_cases == []

    def test_get_test_cases_by_policy_non_existent(self, test_case_store):
        """Test retrieving test cases for non-existent policy returns empty list."""
        test_cases = run_async(
            test_case_store.get_test_cases_by_policy("non-existent-policy")
        )
        assert test_cases == []


class TestUpdateTestCaseUnit:
    """Tests for update_test_case method."""

    def test_update_test_case_name(self, test_case_store, sample_policy):
        """Test updating test case name."""
        created = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Original Name",
                query="Query",
                content="Content",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.8,
            )
        )

        updated = run_async(
            test_case_store.update_test_case(created.id, name="Updated Name")
        )

        assert updated.name == "Updated Name"
        assert updated.query == "Query"  # Unchanged

    def test_update_test_case_multiple_fields(self, test_case_store, sample_policy):
        """Test updating multiple fields at once."""
        created = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Original",
                query="Original Query",
                content="Original Content",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.8,
            )
        )

        updated = run_async(
            test_case_store.update_test_case(
                created.id,
                name="Updated",
                query="Updated Query",
                content="Updated Content",
                expected_status=ValidationStatus.INVALID,
                confidence_threshold=0.9,
                description="New description",
            )
        )

        assert updated.name == "Updated"
        assert updated.query == "Updated Query"
        assert updated.content == "Updated Content"
        assert updated.expected_status == ValidationStatus.INVALID
        assert updated.confidence_threshold == 0.9
        assert updated.description == "New description"

    def test_update_test_case_not_found(self, test_case_store):
        """Test updating non-existent test case raises error."""
        with pytest.raises(ValueError, match="Test case not found"):
            run_async(
                test_case_store.update_test_case("non-existent-id", name="New Name")
            )

    def test_update_test_case_persisted(self, test_case_store, sample_policy):
        """Test that updates are persisted to disk."""
        created = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="Original",
                query="Query",
                content="Content",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.8,
            )
        )

        run_async(
            test_case_store.update_test_case(created.id, name="Updated")
        )

        # Create new store instance to verify persistence
        new_store = TestCaseStore(data_dir=test_case_store.data_dir)
        retrieved = run_async(
            new_store.get_test_case(created.id)
        )

        assert retrieved.name == "Updated"


class TestDeleteTestCaseUnit:
    """Tests for delete_test_case method."""

    def test_delete_test_case_success(self, test_case_store, sample_policy):
        """Test successful test case deletion."""
        created = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name="To Delete",
                query="Query",
                content="Content",
                expected_status=ValidationStatus.VALID,
                confidence_threshold=0.8,
            )
        )

        run_async(
            test_case_store.delete_test_case(created.id)
        )

        # Verify deletion
        result = run_async(
            test_case_store.get_test_case(created.id)
        )
        assert result is None

    def test_delete_test_case_not_found(self, test_case_store):
        """Test deleting non-existent test case raises error."""
        with pytest.raises(ValueError, match="Test case not found"):
            run_async(
                test_case_store.delete_test_case("non-existent-id")
            )


class TestDeleteTestCasesByPolicyUnit:
    """Tests for delete_test_cases_by_policy method."""

    def test_delete_test_cases_by_policy_success(self, test_case_store, sample_policy):
        """Test deleting all test cases for a policy."""
        # Create multiple test cases
        for i in range(3):
            run_async(
                test_case_store.create_test_case(
                    policy_id=sample_policy.id,
                    name=f"Test Case {i}",
                    query=f"Query {i}",
                    content=f"Content {i}",
                    expected_status=ValidationStatus.VALID,
                    confidence_threshold=0.8,
                )
            )

        # Delete all test cases
        run_async(
            test_case_store.delete_test_cases_by_policy(sample_policy.id)
        )

        # Verify deletion
        test_cases = run_async(
            test_case_store.get_test_cases_by_policy(sample_policy.id)
        )
        assert test_cases == []

    def test_delete_test_cases_by_policy_empty(self, test_case_store, sample_policy):
        """Test deleting test cases when none exist (no error)."""
        # Should not raise any error
        run_async(
            test_case_store.delete_test_cases_by_policy(sample_policy.id)
        )

    def test_delete_test_cases_by_policy_non_existent(self, test_case_store):
        """Test deleting test cases for non-existent policy (no error)."""
        # Should not raise any error
        run_async(
            test_case_store.delete_test_cases_by_policy("non-existent-policy")
        )


class TestValidationStatusTypesUnit:
    """Tests for different ValidationStatus types in test cases."""

    @pytest.mark.parametrize(
        "status",
        [
            ValidationStatus.VALID,
            ValidationStatus.INVALID,
            ValidationStatus.SATISFIABLE,
            ValidationStatus.IMPOSSIBLE,
            ValidationStatus.TRANSLATION_AMBIGUOUS,
            ValidationStatus.TOO_COMPLEX,
            ValidationStatus.NO_TRANSLATIONS,
        ],
    )
    def test_create_with_all_status_types(self, test_case_store, sample_policy, status):
        """Test creating test cases with all validation status types."""
        test_case = run_async(
            test_case_store.create_test_case(
                policy_id=sample_policy.id,
                name=f"Test {status.value}",
                query="Query",
                content="Content",
                expected_status=status,
                confidence_threshold=0.8,
            )
        )

        assert test_case.expected_status == status

        # Verify persistence
        retrieved = run_async(
            test_case_store.get_test_case(test_case.id)
        )
        assert retrieved.expected_status == status
