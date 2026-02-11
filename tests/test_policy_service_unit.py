"""
Unit tests for PolicyService.

Tests the PolicyService class for policy management operations including:
- Creating policies (Requirement 8.1, 8.5, 8.6)
- Adding documents (Requirement 8.2)
- Updating documents (Requirement 8.3)
- Deleting policies (Requirement 8.4)
- Listing policies (Requirement 8.7)
"""

import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest

from src.core.models import AddDocumentRequest, CreatePolicyRequest
from src.services.policy_service import PolicyService, PolicyServiceError
from src.storage.policy_store import PolicyStore


@pytest.fixture
def temp_data_dir():
    """Create a temporary directory for test data."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def policy_store(temp_data_dir):
    """Create a PolicyStore with temporary directory."""
    return PolicyStore(data_dir=temp_data_dir)


@pytest.fixture
def policy_service(policy_store):
    """Create a PolicyService with the test PolicyStore."""
    return PolicyService(policy_store=policy_store)


class TestCreatePolicy:
    """Tests for create_policy method (Requirements 8.1, 8.5, 8.6)."""

    def test_create_policy_with_name(self, policy_service):
        """Test creating a policy with just a name."""
        request = CreatePolicyRequest(name="Test Policy")
        policy = asyncio.run(policy_service.create_policy(request))
        
        assert policy is not None
        assert policy.id is not None
        assert policy.name == "Test Policy"
        assert policy.description == ""
        assert policy.created_at is not None
        assert policy.updated_at is not None

    def test_create_policy_with_name_and_description(self, policy_service):
        """Test creating a policy with name and description (Requirement 8.5)."""
        request = CreatePolicyRequest(
            name="HR Policy",
            description="Human resources policy for employee management",
        )
        policy = asyncio.run(policy_service.create_policy(request))
        
        assert policy.name == "HR Policy"
        assert policy.description == "Human resources policy for employee management"

    def test_create_policy_generates_unique_id(self, policy_service):
        """Test that each policy gets a unique ID (Requirement 8.1)."""
        request1 = CreatePolicyRequest(name="Policy 1")
        request2 = CreatePolicyRequest(name="Policy 2")
        
        policy1 = asyncio.run(policy_service.create_policy(request1))
        policy2 = asyncio.run(policy_service.create_policy(request2))
        
        assert policy1.id != policy2.id

    def test_create_policy_records_timestamps(self, policy_service):
        """Test that policy records creation and update timestamps (Requirement 8.6)."""
        request = CreatePolicyRequest(name="Timestamped Policy")
        policy = asyncio.run(policy_service.create_policy(request))
        
        assert policy.created_at is not None
        assert policy.updated_at is not None
        # Initially, created_at and updated_at should be very close
        time_diff = abs((policy.updated_at - policy.created_at).total_seconds())
        assert time_diff < 1.0

    def test_create_policy_empty_name_fails(self, policy_service):
        """Test that creating a policy with empty name fails."""
        request = CreatePolicyRequest(name="")
        
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.create_policy(request))
        
        assert exc_info.value.error_code == "POLICY_NAME_EMPTY"

    def test_create_policy_whitespace_name_fails(self, policy_service):
        """Test that creating a policy with whitespace-only name fails."""
        request = CreatePolicyRequest(name="   ")
        
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.create_policy(request))
        
        assert exc_info.value.error_code == "POLICY_NAME_EMPTY"

    def test_create_policy_initializes_empty_documents(self, policy_service):
        """Test that new policy has empty documents list (Requirement 8.1)."""
        request = CreatePolicyRequest(name="Empty Policy")
        policy = asyncio.run(policy_service.create_policy(request))
        
        assert policy.documents == []


class TestAddDocument:
    """Tests for add_document method (Requirement 8.2)."""

    def test_add_document_to_policy(self, policy_service):
        """Test adding a document to a policy."""
        # Create policy first
        create_request = CreatePolicyRequest(name="Test Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Add document
        doc_content = "只有正式员工才能享受10天以上的休假。"
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content=doc_content,
            filename="rules.txt",
        )
        updated_policy = asyncio.run(policy_service.add_document(add_request))
        
        assert len(updated_policy.documents) == 1
        assert updated_policy.documents[0].filename == "rules.txt"
        assert updated_policy.documents[0].content == doc_content

    def test_add_document_extracts_rules(self, policy_service):
        """Test that adding a document extracts rules (Requirement 8.2)."""
        # Create policy
        create_request = CreatePolicyRequest(name="Rule Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Add document with rules
        doc_content = "只有正式员工才能享受10天以上的休假。"
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content=doc_content,
            filename="rules.txt",
        )
        asyncio.run(policy_service.add_document(add_request))
        
        # Check rules were extracted
        rules = asyncio.run(policy_service.get_policy_rules(policy.id))
        assert len(rules) > 0

    def test_add_document_extracts_variables(self, policy_service):
        """Test that adding a document extracts variables."""
        # Create policy
        create_request = CreatePolicyRequest(name="Variable Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Add document with variable definition
        doc_content = "employee_type: 员工类型，枚举值包括：正式员工、临时员工"
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content=doc_content,
            filename="variables.txt",
        )
        asyncio.run(policy_service.add_document(add_request))
        
        # Check variables were extracted
        variables = asyncio.run(policy_service.get_policy_variables(policy.id))
        assert len(variables) > 0

    def test_add_document_to_nonexistent_policy_fails(self, policy_service):
        """Test that adding document to non-existent policy fails."""
        add_request = AddDocumentRequest(
            policy_id="nonexistent-id",
            content="Some content",
            filename="test.txt",
        )
        
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.add_document(add_request))
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"

    def test_add_document_with_invalid_format_fails(self, policy_service):
        """Test that adding document with invalid format fails."""
        # Create policy
        create_request = CreatePolicyRequest(name="Test Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Try to add document with unsupported format
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="Some content",
            filename="test.pdf",
        )
        
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.add_document(add_request))
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"

    def test_add_document_with_empty_content_fails(self, policy_service):
        """Test that adding document with empty content fails."""
        # Create policy
        create_request = CreatePolicyRequest(name="Test Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Try to add empty document
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="",
            filename="empty.txt",
        )
        
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.add_document(add_request))
        
        assert exc_info.value.error_code == "DOC_EMPTY_CONTENT"

    def test_add_multiple_documents(self, policy_service):
        """Test adding multiple documents to a policy."""
        # Create policy
        create_request = CreatePolicyRequest(name="Multi-Doc Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Add first document
        add_request1 = AddDocumentRequest(
            policy_id=policy.id,
            content="只有正式员工才能享受10天以上的休假。",
            filename="rules1.txt",
        )
        asyncio.run(policy_service.add_document(add_request1))
        
        # Add second document
        add_request2 = AddDocumentRequest(
            policy_id=policy.id,
            content="如果员工年龄大于60则必须退休。",
            filename="rules2.txt",
        )
        updated_policy = asyncio.run(policy_service.add_document(add_request2))
        
        assert len(updated_policy.documents) == 2


class TestUpdateDocument:
    """Tests for update_document method (Requirement 8.3)."""

    def test_update_document_content(self, policy_service):
        """Test updating document content."""
        # Create policy and add document
        create_request = CreatePolicyRequest(name="Update Test Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="Original content with rule.",
            filename="rules.txt",
        )
        policy = asyncio.run(policy_service.add_document(add_request))
        document_id = policy.documents[0].id
        
        # Update document
        new_content = "只有正式员工才能享受15天以上的休假。"
        updated_policy = asyncio.run(
            policy_service.update_document(policy.id, document_id, new_content)
        )
        
        assert updated_policy.documents[0].content == new_content

    def test_update_document_re_extracts_rules(self, policy_service):
        """Test that updating document re-extracts rules (Requirement 8.3)."""
        # Create policy and add document
        create_request = CreatePolicyRequest(name="Re-extract Test")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="只有正式员工才能享受10天以上的休假。",
            filename="rules.txt",
        )
        policy = asyncio.run(policy_service.add_document(add_request))
        document_id = policy.documents[0].id
        
        # Get initial rules
        initial_rules = asyncio.run(policy_service.get_policy_rules(policy.id))
        
        # Update with different rule
        new_content = "如果员工年龄大于60则必须退休。"
        asyncio.run(policy_service.update_document(policy.id, document_id, new_content))
        
        # Get updated rules
        updated_rules = asyncio.run(policy_service.get_policy_rules(policy.id))
        
        # Rules should be different
        assert len(updated_rules) > 0
        # The rule IDs should be different since old rules were deleted
        initial_ids = {r.id for r in initial_rules}
        updated_ids = {r.id for r in updated_rules}
        assert initial_ids != updated_ids

    def test_update_nonexistent_document_fails(self, policy_service):
        """Test that updating non-existent document fails."""
        # Create policy
        create_request = CreatePolicyRequest(name="Test Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(
                policy_service.update_document(
                    policy.id, "nonexistent-doc-id", "New content"
                )
            )
        
        assert exc_info.value.error_code == "POLICY_DOC_NOT_FOUND"

    def test_update_document_in_nonexistent_policy_fails(self, policy_service):
        """Test that updating document in non-existent policy fails."""
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(
                policy_service.update_document(
                    "nonexistent-policy", "doc-id", "New content"
                )
            )
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"


class TestDeletePolicy:
    """Tests for delete_policy method (Requirement 8.4)."""

    def test_delete_policy(self, policy_service):
        """Test deleting a policy."""
        # Create policy
        create_request = CreatePolicyRequest(name="To Delete")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Delete policy
        asyncio.run(policy_service.delete_policy(policy.id))
        
        # Verify policy is deleted
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.get_policy(policy.id))
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"

    def test_delete_policy_removes_documents(self, policy_service):
        """Test that deleting policy removes associated documents (Requirement 8.4)."""
        # Create policy and add document
        create_request = CreatePolicyRequest(name="Policy with Docs")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="Some rule content.",
            filename="rules.txt",
        )
        asyncio.run(policy_service.add_document(add_request))
        
        # Delete policy
        asyncio.run(policy_service.delete_policy(policy.id))
        
        # Verify policy and documents are gone
        with pytest.raises(PolicyServiceError):
            asyncio.run(policy_service.get_policy(policy.id))

    def test_delete_policy_removes_rules(self, policy_service):
        """Test that deleting policy removes associated rules (Requirement 8.4)."""
        # Create policy and add document with rules
        create_request = CreatePolicyRequest(name="Policy with Rules")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="只有正式员工才能享受10天以上的休假。",
            filename="rules.txt",
        )
        asyncio.run(policy_service.add_document(add_request))
        
        # Verify rules exist
        rules = asyncio.run(policy_service.get_policy_rules(policy.id))
        assert len(rules) > 0
        
        # Delete policy
        asyncio.run(policy_service.delete_policy(policy.id))
        
        # Verify policy is gone
        with pytest.raises(PolicyServiceError):
            asyncio.run(policy_service.get_policy_rules(policy.id))

    def test_delete_nonexistent_policy_fails(self, policy_service):
        """Test that deleting non-existent policy fails."""
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.delete_policy("nonexistent-id"))
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"


class TestListPolicies:
    """Tests for list_policies method (Requirement 8.7)."""

    def test_list_policies_empty(self, policy_service):
        """Test listing policies when none exist."""
        policies = asyncio.run(policy_service.list_policies())
        assert policies == []

    def test_list_policies_returns_all(self, policy_service):
        """Test that list_policies returns all policies (Requirement 8.7)."""
        # Create multiple policies
        for i in range(3):
            request = CreatePolicyRequest(name=f"Policy {i}")
            asyncio.run(policy_service.create_policy(request))
        
        # List policies
        policies = asyncio.run(policy_service.list_policies())
        
        assert len(policies) == 3
        names = {p.name for p in policies}
        assert names == {"Policy 0", "Policy 1", "Policy 2"}

    def test_list_policies_includes_basic_info(self, policy_service):
        """Test that listed policies include basic information (Requirement 8.7)."""
        # Create policy with description
        request = CreatePolicyRequest(
            name="Detailed Policy",
            description="A policy with description",
        )
        asyncio.run(policy_service.create_policy(request))
        
        # List policies
        policies = asyncio.run(policy_service.list_policies())
        
        assert len(policies) == 1
        policy = policies[0]
        assert policy.id is not None
        assert policy.name == "Detailed Policy"
        assert policy.description == "A policy with description"
        assert policy.created_at is not None
        assert policy.updated_at is not None


class TestGetPolicy:
    """Tests for get_policy method."""

    def test_get_policy_by_id(self, policy_service):
        """Test getting a policy by ID."""
        # Create policy
        create_request = CreatePolicyRequest(name="Get Test Policy")
        created_policy = asyncio.run(policy_service.create_policy(create_request))
        
        # Get policy
        retrieved_policy = asyncio.run(policy_service.get_policy(created_policy.id))
        
        assert retrieved_policy.id == created_policy.id
        assert retrieved_policy.name == created_policy.name

    def test_get_nonexistent_policy_fails(self, policy_service):
        """Test that getting non-existent policy fails."""
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.get_policy("nonexistent-id"))
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"


class TestGetPolicyRules:
    """Tests for get_policy_rules method."""

    def test_get_policy_rules(self, policy_service):
        """Test getting rules for a policy."""
        # Create policy and add document with rules
        create_request = CreatePolicyRequest(name="Rules Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="只有正式员工才能享受10天以上的休假。",
            filename="rules.txt",
        )
        asyncio.run(policy_service.add_document(add_request))
        
        # Get rules
        rules = asyncio.run(policy_service.get_policy_rules(policy.id))
        
        assert len(rules) > 0
        assert rules[0].policy_id == policy.id

    def test_get_rules_for_nonexistent_policy_fails(self, policy_service):
        """Test that getting rules for non-existent policy fails."""
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.get_policy_rules("nonexistent-id"))
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"


class TestGetPolicyVariables:
    """Tests for get_policy_variables method."""

    def test_get_policy_variables(self, policy_service):
        """Test getting variables for a policy."""
        # Create policy and add document with variables
        create_request = CreatePolicyRequest(name="Variables Policy")
        policy = asyncio.run(policy_service.create_policy(create_request))
        
        add_request = AddDocumentRequest(
            policy_id=policy.id,
            content="employee_type: 员工类型，枚举值包括：正式员工、临时员工",
            filename="variables.txt",
        )
        asyncio.run(policy_service.add_document(add_request))
        
        # Get variables
        variables = asyncio.run(policy_service.get_policy_variables(policy.id))
        
        assert len(variables) > 0
        assert variables[0].policy_id == policy.id

    def test_get_variables_for_nonexistent_policy_fails(self, policy_service):
        """Test that getting variables for non-existent policy fails."""
        with pytest.raises(PolicyServiceError) as exc_info:
            asyncio.run(policy_service.get_policy_variables("nonexistent-id"))
        
        assert exc_info.value.error_code == "POLICY_NOT_FOUND"
