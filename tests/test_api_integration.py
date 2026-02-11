"""
API Integration Tests for SMT Guardrails.

Tests the REST API endpoints end-to-end using FastAPI TestClient.
Covers:
- Policy CRUD operations (Requirements 8.1-8.7)
- Document management (Requirements 1.1-1.5, 8.2, 8.3)
- Single and batch validation (Requirements 5.1-5.6, 10.1-10.4)
- Test case management and execution (Requirements 9.1-9.6)
- Error handling (404, 400 responses)
- End-to-end flows (create policy -> add document -> validate)

All requirements are covered through these integration tests.
"""

import shutil
import tempfile
from typing import Generator

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core.models import ValidationStatus
from src.storage.policy_store import PolicyStore
from src.storage.test_case_store import TestCaseStore


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def temp_data_dir() -> Generator[str, None, None]:
    """Create a temporary directory for test data."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def client(temp_data_dir: str) -> Generator[TestClient, None, None]:
    """Create a test client with isolated storage."""
    policy_store = PolicyStore(data_dir=temp_data_dir)
    test_case_store = TestCaseStore(data_dir=temp_data_dir)
    app = create_app(policy_store=policy_store, test_case_store=test_case_store)
    with TestClient(app) as test_client:
        yield test_client


# ============================================================================
# Health Check Tests
# ============================================================================


class TestHealthCheck:
    """Tests for health check endpoint."""

    def test_health_check(self, client: TestClient):
        """Test health check endpoint returns healthy status."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "smt-guardrails"

    def test_root_endpoint(self, client: TestClient):
        """Test root endpoint returns API information."""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "SMT Guardrails API"
        assert "version" in data
        assert "docs" in data


# ============================================================================
# Policy CRUD Tests
# ============================================================================


class TestPolicyCRUD:
    """Tests for Policy CRUD operations (Requirements 8.1-8.7)."""

    def test_create_policy(self, client: TestClient):
        """Test creating a new policy (Requirement 8.1)."""
        response = client.post(
            "/api/v1/policies",
            json={"name": "Test Policy", "description": "A test policy"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Policy"
        assert data["description"] == "A test policy"
        assert "id" in data
        assert "created_at" in data
        assert "updated_at" in data

    def test_create_policy_without_description(self, client: TestClient):
        """Test creating a policy without description."""
        response = client.post(
            "/api/v1/policies",
            json={"name": "Simple Policy"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Simple Policy"

    def test_create_policy_empty_name_fails(self, client: TestClient):
        """Test that creating policy with empty name fails (400 error)."""
        response = client.post(
            "/api/v1/policies",
            json={"name": ""},
        )
        # FastAPI validation should reject empty name
        assert response.status_code == 422

    def test_list_policies_empty(self, client: TestClient):
        """Test listing policies when none exist (Requirement 8.7)."""
        response = client.get("/api/v1/policies")
        assert response.status_code == 200
        assert response.json() == []

    def test_list_policies(self, client: TestClient):
        """Test listing all policies (Requirement 8.7)."""
        # Create multiple policies
        for i in range(3):
            client.post("/api/v1/policies", json={"name": f"Policy {i}"})

        response = client.get("/api/v1/policies")
        assert response.status_code == 200
        policies = response.json()
        assert len(policies) == 3
        names = {p["name"] for p in policies}
        assert names == {"Policy 0", "Policy 1", "Policy 2"}

    def test_get_policy(self, client: TestClient):
        """Test getting a specific policy by ID."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Get Test Policy"},
        )
        policy_id = create_response.json()["id"]

        # Get policy
        response = client.get(f"/api/v1/policies/{policy_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == policy_id
        assert data["name"] == "Get Test Policy"

    def test_get_nonexistent_policy_returns_404(self, client: TestClient):
        """Test that getting non-existent policy returns 404."""
        response = client.get("/api/v1/policies/nonexistent-id")
        assert response.status_code == 404

    def test_delete_policy(self, client: TestClient):
        """Test deleting a policy (Requirement 8.4)."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "To Delete"},
        )
        policy_id = create_response.json()["id"]

        # Delete policy
        response = client.delete(f"/api/v1/policies/{policy_id}")
        assert response.status_code == 204

        # Verify policy is deleted
        get_response = client.get(f"/api/v1/policies/{policy_id}")
        assert get_response.status_code == 404

    def test_delete_nonexistent_policy_returns_404(self, client: TestClient):
        """Test that deleting non-existent policy returns 404."""
        response = client.delete("/api/v1/policies/nonexistent-id")
        assert response.status_code == 404


# ============================================================================
# Document Management Tests
# ============================================================================


class TestDocumentManagement:
    """Tests for document management (Requirements 1.1-1.5, 8.2, 8.3)."""

    def test_add_document_txt(self, client: TestClient):
        """Test adding a txt document to a policy (Requirements 1.1, 8.2)."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Doc Test Policy"},
        )
        policy_id = create_response.json()["id"]

        # Add document
        response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert len(data["documents"]) == 1
        assert data["documents"][0]["filename"] == "rules.txt"

    def test_add_document_markdown(self, client: TestClient):
        """Test adding a markdown document to a policy (Requirement 1.2)."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Markdown Policy"},
        )
        policy_id = create_response.json()["id"]

        # Add markdown document
        md_content = """# 员工规则

## 休假规则
只有正式员工才能享受10天以上的休假。

## 退休规则
如果员工年龄大于60则必须退休。
"""
        response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": md_content, "filename": "rules.md"},
        )
        assert response.status_code == 201
        data = response.json()
        assert len(data["documents"]) == 1
        assert data["documents"][0]["format"] == "markdown"

    def test_add_document_unsupported_format_fails(self, client: TestClient):
        """Test that adding unsupported format fails (Requirement 1.3)."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Format Test Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to add PDF document
        response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Some content", "filename": "rules.pdf"},
        )
        assert response.status_code == 400

    def test_add_document_empty_content_fails(self, client: TestClient):
        """Test that adding empty document fails (Requirement 1.4)."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Empty Doc Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to add empty document
        response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "", "filename": "empty.txt"},
        )
        # FastAPI validation should reject empty content
        assert response.status_code == 422

    def test_add_document_to_nonexistent_policy_fails(self, client: TestClient):
        """Test that adding document to non-existent policy fails."""
        response = client.post(
            "/api/v1/policies/nonexistent-id/documents",
            json={"content": "Some content", "filename": "test.txt"},
        )
        assert response.status_code == 404

    def test_add_multiple_documents(self, client: TestClient):
        """Test adding multiple documents to a policy."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Multi-Doc Policy"},
        )
        policy_id = create_response.json()["id"]

        # Add first document
        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Rule 1 content.", "filename": "rules1.txt"},
        )

        # Add second document
        response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Rule 2 content.", "filename": "rules2.txt"},
        )
        assert response.status_code == 201
        data = response.json()
        assert len(data["documents"]) == 2

    def test_update_document(self, client: TestClient):
        """Test updating a document (Requirement 8.3)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Update Doc Policy"},
        )
        policy_id = create_response.json()["id"]

        add_response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Original content.", "filename": "rules.txt"},
        )
        document_id = add_response.json()["documents"][0]["id"]

        # Update document
        response = client.put(
            f"/api/v1/policies/{policy_id}/documents/{document_id}",
            json={"content": "Updated content with new rules."},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["documents"][0]["content"] == "Updated content with new rules."

    def test_update_nonexistent_document_fails(self, client: TestClient):
        """Test that updating non-existent document fails."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Update Test Policy"},
        )
        policy_id = create_response.json()["id"]

        response = client.put(
            f"/api/v1/policies/{policy_id}/documents/nonexistent-doc",
            json={"content": "New content"},
        )
        assert response.status_code == 404

    def test_delete_document(self, client: TestClient):
        """Test deleting a document from a policy."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Delete Doc Policy"},
        )
        policy_id = create_response.json()["id"]

        add_response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Document to delete.", "filename": "rules.txt"},
        )
        document_id = add_response.json()["documents"][0]["id"]

        # Delete document
        response = client.delete(
            f"/api/v1/policies/{policy_id}/documents/{document_id}"
        )
        assert response.status_code == 204

        # Verify document is deleted
        get_response = client.get(f"/api/v1/policies/{policy_id}")
        assert len(get_response.json()["documents"]) == 0

    def test_delete_nonexistent_document_fails(self, client: TestClient):
        """Test that deleting non-existent document fails."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Delete Test Policy"},
        )
        policy_id = create_response.json()["id"]

        response = client.delete(
            f"/api/v1/policies/{policy_id}/documents/nonexistent-doc"
        )
        assert response.status_code == 404


# ============================================================================
# Rules and Variables Endpoints Tests
# ============================================================================


class TestRulesAndVariables:
    """Tests for rules and variables endpoints."""

    def test_get_policy_rules(self, client: TestClient):
        """Test getting rules for a policy."""
        # Create policy and add document with rules
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Rules Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Get rules
        response = client.get(f"/api/v1/policies/{policy_id}/rules")
        assert response.status_code == 200
        rules = response.json()
        assert isinstance(rules, list)
        assert len(rules) > 0
        assert rules[0]["policy_id"] == policy_id

    def test_get_rules_nonexistent_policy_fails(self, client: TestClient):
        """Test that getting rules for non-existent policy fails."""
        response = client.get("/api/v1/policies/nonexistent-id/rules")
        assert response.status_code == 404

    def test_get_policy_variables(self, client: TestClient):
        """Test getting variables for a policy."""
        # Create policy and add document with variables
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Variables Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "employee_type: 员工类型，枚举值包括：正式员工、临时员工",
                "filename": "variables.txt",
            },
        )

        # Get variables
        response = client.get(f"/api/v1/policies/{policy_id}/variables")
        assert response.status_code == 200
        variables = response.json()
        assert isinstance(variables, list)
        assert len(variables) > 0
        assert variables[0]["policy_id"] == policy_id

    def test_get_variables_nonexistent_policy_fails(self, client: TestClient):
        """Test that getting variables for non-existent policy fails."""
        response = client.get("/api/v1/policies/nonexistent-id/variables")
        assert response.status_code == 404


# ============================================================================
# Validation Tests
# ============================================================================


class TestValidation:
    """Tests for validation endpoints (Requirements 5.1-5.6, 6.1-6.10)."""

    def test_validate_single_answer(self, client: TestClient):
        """Test validating a single answer."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Validation Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Validate answer
        response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "正式员工可以享受15天的休假。",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert data["policy_id"] == policy_id
        assert "original_answer" in data
        assert "execution_time_ms" in data
        assert "timestamp" in data

    def test_validate_with_options(self, client: TestClient):
        """Test validation with custom options."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Options Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Some rule content.", "filename": "rules.txt"},
        )

        # Validate with options
        response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "Some answer to validate.",
                "timeout_ms": 5000,
                "include_debug_info": True,
                "confidence_threshold": 0.9,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["confidence_threshold"] == 0.9

    def test_validate_nonexistent_policy_fails(self, client: TestClient):
        """Test that validating against non-existent policy fails."""
        response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": "nonexistent-id",
                "answer": "Some answer.",
            },
        )
        assert response.status_code == 404

    def test_validate_empty_answer_fails(self, client: TestClient):
        """Test that validating empty answer fails."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Empty Answer Policy"},
        )
        policy_id = create_response.json()["id"]

        response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "",
            },
        )
        # FastAPI validation should reject empty answer
        assert response.status_code == 422


class TestBatchValidation:
    """Tests for batch validation (Requirements 10.1-10.4)."""

    def test_batch_validate(self, client: TestClient):
        """Test batch validation of multiple answers (Requirement 10.1)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Batch Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Batch validate
        answers = [
            "正式员工可以享受15天的休假。",
            "临时员工可以享受5天的休假。",
            "所有员工都可以休假。",
        ]
        response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": policy_id,
                "answers": answers,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        assert "summary" in data
        assert len(data["results"]) == 3
        assert data["summary"]["total"] == 3

    def test_batch_validate_with_options(self, client: TestClient):
        """Test batch validation with custom options (Requirement 10.3)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Batch Options Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Some rule content.", "filename": "rules.txt"},
        )

        # Batch validate with options
        response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": policy_id,
                "answers": ["Answer 1", "Answer 2"],
                "timeout_ms": 5000,
                "max_concurrency": 2,
                "confidence_threshold": 0.7,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["results"]) == 2

    def test_batch_validate_summary(self, client: TestClient):
        """Test batch validation summary (Requirement 10.4)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Summary Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Some rule content.", "filename": "rules.txt"},
        )

        # Batch validate
        response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": policy_id,
                "answers": ["Answer 1", "Answer 2", "Answer 3"],
            },
        )
        assert response.status_code == 200
        summary = response.json()["summary"]
        assert "total" in summary
        assert "valid" in summary
        assert "invalid" in summary
        assert "unknown" in summary
        assert "failed" in summary
        assert "total_time_ms" in summary
        # Total should equal sum of categories
        assert summary["total"] == 3

    def test_batch_validate_nonexistent_policy_fails(self, client: TestClient):
        """Test that batch validating against non-existent policy fails."""
        response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": "nonexistent-id",
                "answers": ["Answer 1", "Answer 2"],
            },
        )
        assert response.status_code == 404

    def test_batch_validate_empty_answers_fails(self, client: TestClient):
        """Test that batch validating with empty answers list fails."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Empty Batch Policy"},
        )
        policy_id = create_response.json()["id"]

        response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": policy_id,
                "answers": [],
            },
        )
        # FastAPI validation should reject empty answers list
        assert response.status_code == 422


# ============================================================================
# Test Case Management Tests
# ============================================================================


class TestTestCaseManagement:
    """Tests for test case management (Requirements 9.1-9.6)."""

    def test_create_test_case(self, client: TestClient):
        """Test creating a test case (Requirement 9.1)."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Test Case Policy"},
        )
        policy_id = create_response.json()["id"]

        # Create test case
        response = client.post(
            f"/api/v1/policies/{policy_id}/tests",
            json={
                "name": "Valid Employee Test",
                "query": "正式员工可以休多少天假？",
                "content": "正式员工可以享受15天的休假。",
                "expected_status": "VALID",
                "confidence_threshold": 0.8,
                "description": "Test for valid employee vacation",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Valid Employee Test"
        assert data["policy_id"] == policy_id
        assert data["expected_status"] == "VALID"
        assert "id" in data
        assert "created_at" in data

    def test_create_test_case_without_description(self, client: TestClient):
        """Test creating a test case without description."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Simple Test Policy"},
        )
        policy_id = create_response.json()["id"]

        # Create test case without description
        response = client.post(
            f"/api/v1/policies/{policy_id}/tests",
            json={
                "name": "Simple Test",
                "query": "Question?",
                "content": "Answer.",
                "expected_status": "VALID",
            },
        )
        assert response.status_code == 201

    def test_create_test_case_nonexistent_policy_fails(self, client: TestClient):
        """Test that creating test case for non-existent policy fails."""
        response = client.post(
            "/api/v1/policies/nonexistent-id/tests",
            json={
                "name": "Test",
                "query": "Question?",
                "content": "Answer.",
                "expected_status": "VALID",
            },
        )
        assert response.status_code == 404

    def test_list_test_cases(self, client: TestClient):
        """Test listing test cases for a policy."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "List Tests Policy"},
        )
        policy_id = create_response.json()["id"]

        # Create multiple test cases
        for i in range(3):
            client.post(
                f"/api/v1/policies/{policy_id}/tests",
                json={
                    "name": f"Test {i}",
                    "query": f"Question {i}?",
                    "content": f"Answer {i}.",
                    "expected_status": "VALID",
                },
            )

        # List test cases
        response = client.get(f"/api/v1/policies/{policy_id}/tests")
        assert response.status_code == 200
        tests = response.json()
        assert len(tests) == 3
        names = {t["name"] for t in tests}
        assert names == {"Test 0", "Test 1", "Test 2"}

    def test_list_test_cases_empty(self, client: TestClient):
        """Test listing test cases when none exist."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Empty Tests Policy"},
        )
        policy_id = create_response.json()["id"]

        # List test cases
        response = client.get(f"/api/v1/policies/{policy_id}/tests")
        assert response.status_code == 200
        assert response.json() == []

    def test_delete_test_case(self, client: TestClient):
        """Test deleting a test case."""
        # Create policy and test case
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Delete Test Policy"},
        )
        policy_id = create_response.json()["id"]

        test_response = client.post(
            f"/api/v1/policies/{policy_id}/tests",
            json={
                "name": "To Delete",
                "query": "Question?",
                "content": "Answer.",
                "expected_status": "VALID",
            },
        )
        test_id = test_response.json()["id"]

        # Delete test case
        response = client.delete(f"/api/v1/policies/{policy_id}/tests/{test_id}")
        assert response.status_code == 204

        # Verify test case is deleted
        list_response = client.get(f"/api/v1/policies/{policy_id}/tests")
        assert len(list_response.json()) == 0

    def test_delete_nonexistent_test_case_fails(self, client: TestClient):
        """Test that deleting non-existent test case fails."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Delete Fail Policy"},
        )
        policy_id = create_response.json()["id"]

        response = client.delete(
            f"/api/v1/policies/{policy_id}/tests/nonexistent-test"
        )
        assert response.status_code == 404


class TestTestExecution:
    """Tests for test execution (Requirements 9.2, 9.3, 9.4, 9.5, 9.6)."""

    def test_run_single_test(self, client: TestClient):
        """Test running a single test case (Requirement 9.2)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Run Test Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Create test case
        test_response = client.post(
            f"/api/v1/policies/{policy_id}/tests",
            json={
                "name": "Employee Test",
                "query": "正式员工可以休多少天假？",
                "content": "正式员工可以享受15天的休假。",
                "expected_status": "VALID",
            },
        )
        test_id = test_response.json()["id"]

        # Run test
        response = client.post(
            f"/api/v1/policies/{policy_id}/tests/{test_id}/run"
        )
        assert response.status_code == 200
        data = response.json()
        assert "test_case_id" in data
        assert "passed" in data
        assert "expected_status" in data
        assert "actual_status" in data
        assert "validation_result" in data

    def test_run_nonexistent_test_fails(self, client: TestClient):
        """Test that running non-existent test fails."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Run Fail Policy"},
        )
        policy_id = create_response.json()["id"]

        response = client.post(
            f"/api/v1/policies/{policy_id}/tests/nonexistent-test/run"
        )
        assert response.status_code == 404

    def test_run_all_tests(self, client: TestClient):
        """Test running all tests for a policy (Requirement 9.3)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Run All Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Create multiple test cases
        for i in range(3):
            client.post(
                f"/api/v1/policies/{policy_id}/tests",
                json={
                    "name": f"Test {i}",
                    "query": f"Question {i}?",
                    "content": f"Answer {i}.",
                    "expected_status": "VALID",
                },
            )

        # Run all tests
        response = client.post(f"/api/v1/policies/{policy_id}/tests/run")
        assert response.status_code == 200
        data = response.json()
        assert data["policy_id"] == policy_id
        assert data["total_tests"] == 3
        assert "passed" in data
        assert "failed" in data
        assert "results" in data
        assert len(data["results"]) == 3
        assert "execution_time_ms" in data

    def test_run_all_tests_empty(self, client: TestClient):
        """Test running all tests when none exist."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Empty Run Policy"},
        )
        policy_id = create_response.json()["id"]

        # Run all tests
        response = client.post(f"/api/v1/policies/{policy_id}/tests/run")
        assert response.status_code == 200
        data = response.json()
        assert data["total_tests"] == 0
        assert data["passed"] == 0
        assert data["failed"] == 0
        assert data["results"] == []

    def test_run_all_tests_summary(self, client: TestClient):
        """Test that run all tests returns proper summary (Requirement 9.3)."""
        # Create policy and add document
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Summary Run Policy"},
        )
        policy_id = create_response.json()["id"]

        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "Some rule content.", "filename": "rules.txt"},
        )

        # Create test cases
        for i in range(5):
            client.post(
                f"/api/v1/policies/{policy_id}/tests",
                json={
                    "name": f"Test {i}",
                    "query": f"Question {i}?",
                    "content": f"Answer {i}.",
                    "expected_status": "VALID",
                },
            )

        # Run all tests
        response = client.post(f"/api/v1/policies/{policy_id}/tests/run")
        assert response.status_code == 200
        data = response.json()
        # passed + failed should equal total_tests
        assert data["passed"] + data["failed"] == data["total_tests"]
        assert data["total_tests"] == 5


# ============================================================================
# End-to-End Flow Tests
# ============================================================================


class TestEndToEndFlows:
    """Tests for end-to-end flows covering all requirements."""

    def test_complete_policy_workflow(self, client: TestClient):
        """Test complete workflow: create policy -> add document -> validate."""
        # Step 1: Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={
                "name": "HR Policy",
                "description": "Human resources policy for employee management",
            },
        )
        assert create_response.status_code == 201
        policy_id = create_response.json()["id"]

        # Step 2: Add document with rules
        doc_content = """# 员工规则

## 休假规则
只有正式员工才能享受10天以上的休假。

## 变量定义
employee_type: 员工类型，枚举值包括：正式员工、临时员工
vacation_days: 休假天数，整数类型
"""
        add_doc_response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": doc_content, "filename": "hr_rules.md"},
        )
        assert add_doc_response.status_code == 201

        # Step 3: Verify rules were extracted
        rules_response = client.get(f"/api/v1/policies/{policy_id}/rules")
        assert rules_response.status_code == 200
        rules = rules_response.json()
        assert len(rules) > 0

        # Step 4: Verify variables were extracted
        vars_response = client.get(f"/api/v1/policies/{policy_id}/variables")
        assert vars_response.status_code == 200
        variables = vars_response.json()
        assert len(variables) > 0

        # Step 5: Validate an answer
        validate_response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "正式员工可以享受15天的休假。",
            },
        )
        assert validate_response.status_code == 200
        result = validate_response.json()
        assert result["policy_id"] == policy_id
        assert "status" in result

    def test_policy_with_test_cases_workflow(self, client: TestClient):
        """Test workflow: create policy -> add document -> create tests -> run tests."""
        # Step 1: Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Test Workflow Policy"},
        )
        policy_id = create_response.json()["id"]

        # Step 2: Add document
        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Step 3: Create test cases
        test_cases = [
            {
                "name": "Valid Full-time Employee",
                "query": "正式员工可以休多少天假？",
                "content": "正式员工可以享受15天的休假。",
                "expected_status": "VALID",
            },
            {
                "name": "Invalid Temp Employee",
                "query": "临时员工可以休多少天假？",
                "content": "临时员工可以享受20天的休假。",
                "expected_status": "INVALID",
            },
        ]
        for tc in test_cases:
            response = client.post(
                f"/api/v1/policies/{policy_id}/tests",
                json=tc,
            )
            assert response.status_code == 201

        # Step 4: Run all tests
        run_response = client.post(f"/api/v1/policies/{policy_id}/tests/run")
        assert run_response.status_code == 200
        result = run_response.json()
        assert result["total_tests"] == 2
        assert len(result["results"]) == 2

    def test_batch_validation_workflow(self, client: TestClient):
        """Test workflow: create policy -> add document -> batch validate."""
        # Step 1: Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Batch Workflow Policy"},
        )
        policy_id = create_response.json()["id"]

        # Step 2: Add document
        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Step 3: Batch validate multiple answers
        answers = [
            "正式员工可以享受15天的休假。",
            "临时员工可以享受5天的休假。",
            "所有员工都可以休假。",
            "正式员工必须工作。",
        ]
        batch_response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": policy_id,
                "answers": answers,
                "max_concurrency": 2,
            },
        )
        assert batch_response.status_code == 200
        result = batch_response.json()
        assert result["summary"]["total"] == 4
        assert len(result["results"]) == 4

    def test_document_update_workflow(self, client: TestClient):
        """Test workflow: create policy -> add document -> update document -> validate."""
        # Step 1: Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Update Workflow Policy"},
        )
        policy_id = create_response.json()["id"]

        # Step 2: Add initial document
        add_response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )
        document_id = add_response.json()["documents"][0]["id"]

        # Step 3: Update document with new rules
        update_response = client.put(
            f"/api/v1/policies/{policy_id}/documents/{document_id}",
            json={"content": "所有员工都可以享受5天以上的休假。"},
        )
        assert update_response.status_code == 200

        # Step 4: Validate against updated rules
        validate_response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "临时员工可以享受6天的休假。",
            },
        )
        assert validate_response.status_code == 200

    def test_policy_cleanup_workflow(self, client: TestClient):
        """Test workflow: create policy -> add data -> delete policy -> verify cleanup."""
        # Step 1: Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Cleanup Workflow Policy"},
        )
        policy_id = create_response.json()["id"]

        # Step 2: Add document
        client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={
                "content": "只有正式员工才能享受10天以上的休假。",
                "filename": "rules.txt",
            },
        )

        # Step 3: Create test case
        client.post(
            f"/api/v1/policies/{policy_id}/tests",
            json={
                "name": "Test",
                "query": "Question?",
                "content": "Answer.",
                "expected_status": "VALID",
            },
        )

        # Step 4: Delete policy
        delete_response = client.delete(f"/api/v1/policies/{policy_id}")
        assert delete_response.status_code == 204

        # Step 5: Verify all data is cleaned up
        assert client.get(f"/api/v1/policies/{policy_id}").status_code == 404
        assert client.get(f"/api/v1/policies/{policy_id}/rules").status_code == 404
        assert client.get(f"/api/v1/policies/{policy_id}/variables").status_code == 404


# ============================================================================
# Error Handling Tests
# ============================================================================


class TestErrorHandling:
    """Tests for error handling across all endpoints."""

    def test_invalid_json_body(self, client: TestClient):
        """Test that invalid JSON body returns proper error."""
        response = client.post(
            "/api/v1/policies",
            content="not valid json",
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422

    def test_missing_required_fields(self, client: TestClient):
        """Test that missing required fields returns proper error."""
        response = client.post(
            "/api/v1/policies",
            json={},  # Missing required 'name' field
        )
        assert response.status_code == 422

    def test_invalid_validation_status(self, client: TestClient):
        """Test that invalid validation status returns proper error."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Invalid Status Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to create test case with invalid status
        response = client.post(
            f"/api/v1/policies/{policy_id}/tests",
            json={
                "name": "Test",
                "query": "Question?",
                "content": "Answer.",
                "expected_status": "INVALID_STATUS",  # Invalid enum value
            },
        )
        assert response.status_code == 422

    def test_invalid_confidence_threshold(self, client: TestClient):
        """Test that invalid confidence threshold returns proper error."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Invalid Threshold Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to validate with invalid confidence threshold
        response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "Some answer.",
                "confidence_threshold": 1.5,  # Invalid: > 1.0
            },
        )
        assert response.status_code == 422

    def test_invalid_timeout(self, client: TestClient):
        """Test that invalid timeout returns proper error."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Invalid Timeout Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to validate with invalid timeout
        response = client.post(
            "/api/v1/validate",
            json={
                "policy_id": policy_id,
                "answer": "Some answer.",
                "timeout_ms": 100,  # Invalid: < 1000
            },
        )
        assert response.status_code == 422

    def test_invalid_max_concurrency(self, client: TestClient):
        """Test that invalid max concurrency returns proper error."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Invalid Concurrency Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to batch validate with invalid concurrency
        response = client.post(
            "/api/v1/validate/batch",
            json={
                "policy_id": policy_id,
                "answers": ["Answer 1"],
                "max_concurrency": 100,  # Invalid: > 20
            },
        )
        assert response.status_code == 422

    def test_whitespace_only_content(self, client: TestClient):
        """Test that whitespace-only content is handled properly."""
        # Create policy
        create_response = client.post(
            "/api/v1/policies",
            json={"name": "Whitespace Policy"},
        )
        policy_id = create_response.json()["id"]

        # Try to add document with whitespace-only content
        response = client.post(
            f"/api/v1/policies/{policy_id}/documents",
            json={"content": "   ", "filename": "whitespace.txt"},
        )
        # Should fail validation or return error
        assert response.status_code in (400, 422)


# ============================================================================
# Concurrent Operations Tests
# ============================================================================


class TestConcurrentOperations:
    """Tests for concurrent operations."""

    def test_multiple_policies_isolation(self, client: TestClient):
        """Test that multiple policies are properly isolated."""
        # Create two policies
        policy1_response = client.post(
            "/api/v1/policies",
            json={"name": "Policy 1"},
        )
        policy1_id = policy1_response.json()["id"]

        policy2_response = client.post(
            "/api/v1/policies",
            json={"name": "Policy 2"},
        )
        policy2_id = policy2_response.json()["id"]

        # Add different documents to each
        client.post(
            f"/api/v1/policies/{policy1_id}/documents",
            json={"content": "Rule for policy 1.", "filename": "rules1.txt"},
        )
        client.post(
            f"/api/v1/policies/{policy2_id}/documents",
            json={"content": "Rule for policy 2.", "filename": "rules2.txt"},
        )

        # Verify isolation
        policy1 = client.get(f"/api/v1/policies/{policy1_id}").json()
        policy2 = client.get(f"/api/v1/policies/{policy2_id}").json()

        assert len(policy1["documents"]) == 1
        assert len(policy2["documents"]) == 1
        assert policy1["documents"][0]["content"] != policy2["documents"][0]["content"]

    def test_delete_policy_does_not_affect_others(self, client: TestClient):
        """Test that deleting one policy doesn't affect others."""
        # Create two policies
        policy1_response = client.post(
            "/api/v1/policies",
            json={"name": "Policy to Keep"},
        )
        policy1_id = policy1_response.json()["id"]

        policy2_response = client.post(
            "/api/v1/policies",
            json={"name": "Policy to Delete"},
        )
        policy2_id = policy2_response.json()["id"]

        # Delete second policy
        client.delete(f"/api/v1/policies/{policy2_id}")

        # Verify first policy still exists
        response = client.get(f"/api/v1/policies/{policy1_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "Policy to Keep"
