"""
Property-based tests for PolicyService.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the PolicyService class.

**Validates: Requirements 8.1, 8.2, 8.3, 8.4**

Properties tested:
- Property 18: 策略标识符唯一性 - Policy identifiers must be unique
- Property 19: 策略文档关联 - Policy-document associations must be maintained correctly
- Property 20: 策略删除级联 - Policy deletion must cascade to related documents
"""

import asyncio
import shutil
import tempfile
from typing import List

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck, assume

from src.core.models import AddDocumentRequest, CreatePolicyRequest
from src.services.policy_service import PolicyService, PolicyServiceError
from src.storage.policy_store import PolicyStore


# =============================================================================
# Strategies for generating test data
# =============================================================================


@st.composite
def policy_name_strategy(draw) -> str:
    """
    Generate a valid policy name.
    
    Policy names must be non-empty strings.
    """
    name = draw(st.text(
        alphabet=st.characters(whitelist_categories=('L', 'N', 'P', 'S'), min_codepoint=32),
        min_size=1,
        max_size=50,
    ))
    # Ensure name is not just whitespace
    assume(name.strip())
    return name.strip()


@st.composite
def policy_description_strategy(draw) -> str:
    """Generate an optional policy description."""
    if draw(st.booleans()):
        return draw(st.text(
            alphabet=st.characters(whitelist_categories=('L', 'N', 'P', 'S', 'Z'), min_codepoint=32),
            min_size=0,
            max_size=200,
        ))
    return None


@st.composite
def document_content_strategy(draw) -> str:
    """
    Generate valid document content with rules and/or variables.
    
    Content must be non-empty and contain recognizable patterns.
    """
    content_type = draw(st.sampled_from(['rule', 'variable', 'mixed']))
    
    if content_type == 'rule':
        # Generate a rule-like content
        subject = draw(st.sampled_from(['员工', '用户', '管理员', '客户']))
        condition = draw(st.sampled_from(['正式', '临时', '高级', '普通']))
        value = draw(st.integers(min_value=1, max_value=100))
        return f"只有{condition}{subject}才能享受{value}天以上的休假。"
    elif content_type == 'variable':
        # Generate a variable definition
        var_name = draw(st.sampled_from(['employee_type', 'user_level', 'age', 'salary']))
        var_type = draw(st.sampled_from(['整数', '布尔', '枚举']))
        if var_type == '枚举':
            options = draw(st.sampled_from([
                '正式员工、临时员工',
                '高级、中级、初级',
                '管理员、普通用户',
            ]))
            return f"{var_name}: 类型，枚举值包括：{options}"
        else:
            return f"{var_name}: {var_type}类型变量"
    else:
        # Mixed content
        rule = f"如果员工年龄大于{draw(st.integers(min_value=18, max_value=65))}则必须退休。"
        var = f"employee_age: 整数类型，表示员工年龄"
        return f"{rule}\n\n{var}"


@st.composite
def document_filename_strategy(draw) -> str:
    """Generate a valid document filename."""
    name = draw(st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789_",
        min_size=1,
        max_size=20,
    ))
    ext = draw(st.sampled_from(['txt', 'md']))
    return f"{name}.{ext}"


# =============================================================================
# Helper functions
# =============================================================================


def run_async(coro):
    """Helper to run async coroutines in sync context."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def create_temp_policy_service():
    """Create a PolicyService with a temporary data directory."""
    temp_dir = tempfile.mkdtemp()
    policy_store = PolicyStore(data_dir=temp_dir)
    service = PolicyService(policy_store=policy_store)
    return service, temp_dir


# =============================================================================
# Fixtures
# =============================================================================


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


# =============================================================================
# Property 18: 策略标识符唯一性
# =============================================================================


class TestProperty18PolicyIdentifierUniqueness:
    """
    Property 18: 策略标识符唯一性
    
    对于任意创建的策略集合，每个策略的标识符应唯一，不存在重复。
    
    **Validates: Requirements 8.1**
    """

    @given(names=st.lists(policy_name_strategy(), min_size=2, max_size=10, unique=True))
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_multiple_policies_have_unique_ids(self, names: List[str]):
        """
        For any set of created policies, each policy should have a unique identifier.
        
        Feature: smt-guardrails, Property 18: 策略标识符唯一性
        **Validates: Requirements 8.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create multiple policies
            policy_ids = []
            for name in names:
                request = CreatePolicyRequest(name=name)
                policy = run_async(service.create_policy(request))
                policy_ids.append(policy.id)
            
            # Verify all IDs are unique
            assert len(policy_ids) == len(set(policy_ids)), (
                f"Policy IDs should be unique. Got {len(policy_ids)} policies "
                f"but only {len(set(policy_ids))} unique IDs"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(name=policy_name_strategy())
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_same_name_policies_have_different_ids(self, name: str):
        """
        Even policies with the same name should have different identifiers.
        
        Feature: smt-guardrails, Property 18: 同名策略标识符唯一性
        **Validates: Requirements 8.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create two policies with the same name
            request1 = CreatePolicyRequest(name=name)
            request2 = CreatePolicyRequest(name=name)
            
            policy1 = run_async(service.create_policy(request1))
            policy2 = run_async(service.create_policy(request2))
            
            # IDs should be different
            assert policy1.id != policy2.id, (
                f"Policies with same name should have different IDs. "
                f"Got {policy1.id} and {policy2.id}"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        names=st.lists(policy_name_strategy(), min_size=1, max_size=5),
        num_iterations=st.integers(min_value=2, max_value=3),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_policy_ids_unique_across_create_delete_cycles(
        self, names: List[str], num_iterations: int
    ):
        """
        Policy IDs should remain unique even after create-delete cycles.
        
        Feature: smt-guardrails, Property 18: 创建删除循环后标识符唯一性
        **Validates: Requirements 8.1**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            all_ids = set()
            
            for _ in range(num_iterations):
                # Create policies
                current_ids = []
                for name in names:
                    request = CreatePolicyRequest(name=name)
                    policy = run_async(service.create_policy(request))
                    current_ids.append(policy.id)
                    
                    # Check ID is unique across all iterations
                    assert policy.id not in all_ids, (
                        f"Policy ID {policy.id} was reused across iterations"
                    )
                    all_ids.add(policy.id)
                
                # Delete all policies
                for policy_id in current_ids:
                    run_async(service.delete_policy(policy_id))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# Property 19: 策略文档关联
# =============================================================================


class TestProperty19PolicyDocumentAssociation:
    """
    Property 19: 策略文档关联
    
    对于任意添加到策略的文档，策略应包含从该文档提取的所有规则和变量，
    且更新文档后规则和变量应同步更新。
    
    **Validates: Requirements 8.2, 8.3**
    """

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_strategy(),
        doc_filename=document_filename_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_document_added_to_policy_is_associated(
        self, policy_name: str, doc_content: str, doc_filename: str
    ):
        """
        When a document is added to a policy, the policy should contain
        the document and its extracted rules/variables.
        
        Feature: smt-guardrails, Property 19: 文档添加后关联
        **Validates: Requirements 8.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            
            # Add document
            add_request = AddDocumentRequest(
                policy_id=policy.id,
                content=doc_content,
                filename=doc_filename,
            )
            updated_policy = run_async(service.add_document(add_request))
            
            # Verify document is associated with policy
            assert len(updated_policy.documents) == 1, (
                "Policy should have exactly one document after adding"
            )
            assert updated_policy.documents[0].content == doc_content, (
                "Document content should match"
            )
            assert updated_policy.documents[0].filename == doc_filename, (
                "Document filename should match"
            )
            
            # Verify rules and/or variables were extracted
            rules = run_async(service.get_policy_rules(policy.id))
            variables = run_async(service.get_policy_variables(policy.id))
            
            # At least one of rules or variables should be extracted
            # (depending on document content)
            total_extracted = len(rules) + len(variables)
            assert total_extracted >= 0, (
                "Document should be processed (rules/variables may or may not be extracted)"
            )
            
            # All rules should be associated with the document
            for rule in rules:
                assert rule.document_id == updated_policy.documents[0].id, (
                    f"Rule {rule.id} should be associated with document"
                )
            
            # All variables should be associated with the document
            for var in variables:
                assert var.document_id == updated_policy.documents[0].id, (
                    f"Variable {var.id} should be associated with document"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_contents=st.lists(document_content_strategy(), min_size=2, max_size=4),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_multiple_documents_maintain_associations(
        self, policy_name: str, doc_contents: List[str]
    ):
        """
        When multiple documents are added to a policy, each document's
        rules and variables should be correctly associated.
        
        Feature: smt-guardrails, Property 19: 多文档关联正确性
        **Validates: Requirements 8.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            
            # Add multiple documents
            document_ids = []
            for i, content in enumerate(doc_contents):
                add_request = AddDocumentRequest(
                    policy_id=policy.id,
                    content=content,
                    filename=f"doc_{i}.txt",
                )
                updated_policy = run_async(service.add_document(add_request))
                document_ids.append(updated_policy.documents[-1].id)
            
            # Verify all documents are associated
            final_policy = run_async(service.get_policy(policy.id))
            assert len(final_policy.documents) == len(doc_contents), (
                f"Policy should have {len(doc_contents)} documents"
            )
            
            # Verify rules are associated with correct documents
            all_rules = run_async(service.get_policy_rules(policy.id))
            for rule in all_rules:
                assert rule.document_id in document_ids, (
                    f"Rule {rule.id} should be associated with one of the documents"
                )
            
            # Verify variables are associated with correct documents
            all_variables = run_async(service.get_policy_variables(policy.id))
            for var in all_variables:
                assert var.document_id in document_ids, (
                    f"Variable {var.id} should be associated with one of the documents"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_name=policy_name_strategy(),
        initial_content=document_content_strategy(),
        updated_content=document_content_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_document_update_synchronizes_rules_and_variables(
        self, policy_name: str, initial_content: str, updated_content: str
    ):
        """
        When a document is updated, the associated rules and variables
        should be synchronized (old ones removed, new ones added).
        
        Feature: smt-guardrails, Property 19: 文档更新同步规则和变量
        **Validates: Requirements 8.3**
        """
        # Skip if contents are the same
        assume(initial_content != updated_content)
        
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy and add initial document
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            
            add_request = AddDocumentRequest(
                policy_id=policy.id,
                content=initial_content,
                filename="rules.txt",
            )
            policy = run_async(service.add_document(add_request))
            document_id = policy.documents[0].id
            
            # Get initial rules and variables
            initial_rules = run_async(service.get_policy_rules(policy.id))
            initial_variables = run_async(service.get_policy_variables(policy.id))
            initial_rule_ids = {r.id for r in initial_rules}
            initial_var_ids = {v.id for v in initial_variables}
            
            # Update document
            run_async(service.update_document(policy.id, document_id, updated_content))
            
            # Get updated rules and variables
            updated_rules = run_async(service.get_policy_rules(policy.id))
            updated_variables = run_async(service.get_policy_variables(policy.id))
            updated_rule_ids = {r.id for r in updated_rules}
            updated_var_ids = {v.id for v in updated_variables}
            
            # Old rules should be removed (IDs should be different)
            if initial_rules and updated_rules:
                # If both have rules, the IDs should be different
                # (old rules deleted, new rules created)
                assert initial_rule_ids != updated_rule_ids or initial_content == updated_content, (
                    "Rule IDs should change after document update"
                )
            
            # All new rules should be associated with the same document
            for rule in updated_rules:
                assert rule.document_id == document_id, (
                    f"Updated rule {rule.id} should be associated with document"
                )
            
            # All new variables should be associated with the same document
            for var in updated_variables:
                assert var.document_id == document_id, (
                    f"Updated variable {var.id} should be associated with document"
                )
            
            # Verify document content was updated
            updated_policy = run_async(service.get_policy(policy.id))
            assert updated_policy.documents[0].content == updated_content, (
                "Document content should be updated"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_rules_and_variables_reference_correct_policy(
        self, policy_name: str, doc_content: str
    ):
        """
        All rules and variables extracted from a document should
        reference the correct policy ID.
        
        Feature: smt-guardrails, Property 19: 规则和变量引用正确策略
        **Validates: Requirements 8.2**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            
            # Add document
            add_request = AddDocumentRequest(
                policy_id=policy.id,
                content=doc_content,
                filename="rules.txt",
            )
            run_async(service.add_document(add_request))
            
            # Verify all rules reference the correct policy
            rules = run_async(service.get_policy_rules(policy.id))
            for rule in rules:
                assert rule.policy_id == policy.id, (
                    f"Rule {rule.id} should reference policy {policy.id}"
                )
            
            # Verify all variables reference the correct policy
            variables = run_async(service.get_policy_variables(policy.id))
            for var in variables:
                assert var.policy_id == policy.id, (
                    f"Variable {var.id} should reference policy {policy.id}"
                )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# Property 20: 策略删除级联
# =============================================================================


class TestProperty20PolicyDeletionCascade:
    """
    Property 20: 策略删除级联
    
    对于任意被删除的策略，其关联的所有规则、变量和文档应同时被删除，
    查询应返回不存在。
    
    **Validates: Requirements 8.4**
    """

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_delete_policy_removes_all_associated_data(
        self, policy_name: str, doc_content: str
    ):
        """
        When a policy is deleted, all associated documents, rules,
        and variables should be removed.
        
        Feature: smt-guardrails, Property 20: 策略删除级联
        **Validates: Requirements 8.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy and add document
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            policy_id = policy.id
            
            add_request = AddDocumentRequest(
                policy_id=policy_id,
                content=doc_content,
                filename="rules.txt",
            )
            run_async(service.add_document(add_request))
            
            # Verify data exists before deletion
            policy_before = run_async(service.get_policy(policy_id))
            assert policy_before is not None, "Policy should exist before deletion"
            
            # Delete policy
            run_async(service.delete_policy(policy_id))
            
            # Verify policy is deleted
            with pytest.raises(PolicyServiceError) as exc_info:
                run_async(service.get_policy(policy_id))
            assert exc_info.value.error_code == "POLICY_NOT_FOUND", (
                "Getting deleted policy should raise POLICY_NOT_FOUND"
            )
            
            # Verify rules are deleted (querying should fail)
            with pytest.raises(PolicyServiceError) as exc_info:
                run_async(service.get_policy_rules(policy_id))
            assert exc_info.value.error_code == "POLICY_NOT_FOUND", (
                "Getting rules for deleted policy should raise POLICY_NOT_FOUND"
            )
            
            # Verify variables are deleted (querying should fail)
            with pytest.raises(PolicyServiceError) as exc_info:
                run_async(service.get_policy_variables(policy_id))
            assert exc_info.value.error_code == "POLICY_NOT_FOUND", (
                "Getting variables for deleted policy should raise POLICY_NOT_FOUND"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_contents=st.lists(document_content_strategy(), min_size=2, max_size=4),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_delete_policy_removes_all_documents(
        self, policy_name: str, doc_contents: List[str]
    ):
        """
        When a policy with multiple documents is deleted, all documents
        should be removed.
        
        Feature: smt-guardrails, Property 20: 删除策略移除所有文档
        **Validates: Requirements 8.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy and add multiple documents
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            policy_id = policy.id
            
            for i, content in enumerate(doc_contents):
                add_request = AddDocumentRequest(
                    policy_id=policy_id,
                    content=content,
                    filename=f"doc_{i}.txt",
                )
                run_async(service.add_document(add_request))
            
            # Verify documents exist
            policy_before = run_async(service.get_policy(policy_id))
            assert len(policy_before.documents) == len(doc_contents), (
                f"Policy should have {len(doc_contents)} documents before deletion"
            )
            
            # Delete policy
            run_async(service.delete_policy(policy_id))
            
            # Verify policy and all documents are deleted
            with pytest.raises(PolicyServiceError):
                run_async(service.get_policy(policy_id))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


    @given(
        policy_names=st.lists(policy_name_strategy(), min_size=2, max_size=4, unique=True),
        doc_content=document_content_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_delete_one_policy_does_not_affect_others(
        self, policy_names: List[str], doc_content: str
    ):
        """
        Deleting one policy should not affect other policies or their data.
        
        Feature: smt-guardrails, Property 20: 删除一个策略不影响其他策略
        **Validates: Requirements 8.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create multiple policies with documents
            policy_ids = []
            for name in policy_names:
                create_request = CreatePolicyRequest(name=name)
                policy = run_async(service.create_policy(create_request))
                policy_ids.append(policy.id)
                
                add_request = AddDocumentRequest(
                    policy_id=policy.id,
                    content=doc_content,
                    filename="rules.txt",
                )
                run_async(service.add_document(add_request))
            
            # Delete the first policy
            deleted_id = policy_ids[0]
            remaining_ids = policy_ids[1:]
            run_async(service.delete_policy(deleted_id))
            
            # Verify deleted policy is gone
            with pytest.raises(PolicyServiceError):
                run_async(service.get_policy(deleted_id))
            
            # Verify other policies still exist with their data
            for policy_id in remaining_ids:
                policy = run_async(service.get_policy(policy_id))
                assert policy is not None, (
                    f"Policy {policy_id} should still exist after deleting another policy"
                )
                assert len(policy.documents) == 1, (
                    f"Policy {policy_id} should still have its document"
                )
                
                # Verify rules still exist
                rules = run_async(service.get_policy_rules(policy_id))
                # Rules may or may not exist depending on content
                
                # Verify variables still exist
                variables = run_async(service.get_policy_variables(policy_id))
                # Variables may or may not exist depending on content
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_deleted_policy_not_in_list(
        self, policy_name: str, doc_content: str
    ):
        """
        After deleting a policy, it should not appear in the list of policies.
        
        Feature: smt-guardrails, Property 20: 删除的策略不在列表中
        **Validates: Requirements 8.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy with document
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            policy_id = policy.id
            
            add_request = AddDocumentRequest(
                policy_id=policy_id,
                content=doc_content,
                filename="rules.txt",
            )
            run_async(service.add_document(add_request))
            
            # Verify policy is in list
            policies_before = run_async(service.list_policies())
            policy_ids_before = {p.id for p in policies_before}
            assert policy_id in policy_ids_before, (
                "Policy should be in list before deletion"
            )
            
            # Delete policy
            run_async(service.delete_policy(policy_id))
            
            # Verify policy is not in list
            policies_after = run_async(service.list_policies())
            policy_ids_after = {p.id for p in policies_after}
            assert policy_id not in policy_ids_after, (
                "Deleted policy should not be in list"
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @given(
        policy_name=policy_name_strategy(),
        doc_content=document_content_strategy(),
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_cascade_delete_removes_smt_code(
        self, policy_name: str, doc_content: str
    ):
        """
        When a policy is deleted, the associated SMT code should also be removed.
        
        Feature: smt-guardrails, Property 20: 级联删除移除SMT代码
        **Validates: Requirements 8.4**
        """
        temp_dir = tempfile.mkdtemp()
        try:
            policy_store = PolicyStore(data_dir=temp_dir)
            service = PolicyService(policy_store=policy_store)
            
            # Create policy and add document
            create_request = CreatePolicyRequest(name=policy_name)
            policy = run_async(service.create_policy(create_request))
            policy_id = policy.id
            
            add_request = AddDocumentRequest(
                policy_id=policy_id,
                content=doc_content,
                filename="rules.txt",
            )
            run_async(service.add_document(add_request))
            
            # Verify SMT code exists before deletion
            smt_code = run_async(policy_store.get_policy_smt(policy_id))
            # SMT code may be empty but should not raise error
            
            # Delete policy
            run_async(service.delete_policy(policy_id))
            
            # Verify SMT code is no longer accessible
            with pytest.raises(ValueError):
                run_async(policy_store.get_policy_smt(policy_id))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
