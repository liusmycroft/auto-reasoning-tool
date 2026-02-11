"""
Unit tests for PolicyStore.

Tests the PolicyStore class for:
- Policy CRUD operations
- Document management
- Rule storage and querying
- Variable storage and querying
- SMT-LIB code management
- JSON file persistence

Requirements tested:
- 7.1: WHEN 新规则被添加到PolicyStore THEN PolicyStore SHALL 持久化存储该规则的SMT-LIB表示
- 7.2: WHEN 用户请求查看已存储的规则 THEN PolicyStore SHALL 返回所有规则的列表
- 7.3: WHEN 用户请求删除特定规则 THEN PolicyStore SHALL 移除该规则并更新存储
- 7.4: WHEN 用户请求清空策略规则 THEN PolicyStore SHALL 删除所有已存储的规则和变量
- 7.5: THE PolicyStore SHALL 支持按文档来源查询规则
"""

import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest

from src.core.models import (
    ComparisonOperator,
    Conclusion,
    Condition,
    EnumOption,
    Rule,
    RuleType,
    SourceLocation,
    Variable,
    VariableType,
)
from src.storage.policy_store import PolicyStore


@pytest.fixture
def temp_data_dir():
    """Create a temporary directory for test data."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def policy_store(temp_data_dir):
    """Create a PolicyStore instance with temporary directory."""
    return PolicyStore(data_dir=temp_data_dir)


@pytest.fixture
def sample_rule():
    """Create a sample rule for testing."""
    return Rule(
        id="rule-001",
        type=RuleType.CONDITIONAL,
        condition=Condition(
            subject="employee_type",
            predicate="equals",
            object="full_time",
            operator=ComparisonOperator.EQ,
        ),
        conclusion=Conclusion(
            subject="vacation_days",
            predicate="greater_than",
            object=10,
            operator=ComparisonOperator.GT,
        ),
        source_text="只有正式员工才能享受10天以上的休假",
        source_location=SourceLocation(
            document_id="doc-001",
            section_index=0,
            line_number=1,
        ),
        referenced_variables=["employee_type", "vacation_days"],
    )


@pytest.fixture
def sample_variable():
    """Create a sample variable for testing."""
    return Variable(
        id="var-001",
        name="employee_type",
        type=VariableType.ENUM,
        description="员工类型",
        enum_options=[
            EnumOption(value="full_time", description="正式员工"),
            EnumOption(value="part_time", description="临时员工"),
        ],
        source_text="employee_type: 员工类型，枚举值包括正式员工、临时员工",
        source_location=SourceLocation(
            document_id="doc-001",
            section_index=0,
            line_number=2,
        ),
    )


class TestPolicyManagement:
    """Tests for policy CRUD operations."""

    @pytest.mark.asyncio
    async def test_create_policy(self, policy_store):
        """Test creating a new policy."""
        policy = await policy_store.create_policy(
            name="Test Policy",
            description="A test policy for validation",
        )
        
        assert policy.id is not None
        assert policy.name == "Test Policy"
        assert policy.description == "A test policy for validation"
        assert policy.documents == []
        assert policy.created_at is not None
        assert policy.updated_at is not None

    @pytest.mark.asyncio
    async def test_create_policy_without_description(self, policy_store):
        """Test creating a policy without description."""
        policy = await policy_store.create_policy(name="Minimal Policy")
        
        assert policy.name == "Minimal Policy"
        assert policy.description == ""

    @pytest.mark.asyncio
    async def test_get_policy(self, policy_store):
        """Test retrieving a policy by ID."""
        created = await policy_store.create_policy(name="Get Test")
        
        retrieved = await policy_store.get_policy(created.id)
        
        assert retrieved is not None
        assert retrieved.id == created.id
        assert retrieved.name == "Get Test"

    @pytest.mark.asyncio
    async def test_get_nonexistent_policy(self, policy_store):
        """Test retrieving a non-existent policy returns None."""
        result = await policy_store.get_policy("nonexistent-id")
        assert result is None

    @pytest.mark.asyncio
    async def test_update_policy(self, policy_store):
        """Test updating policy metadata."""
        policy = await policy_store.create_policy(name="Original Name")
        
        updated = await policy_store.update_policy(
            policy.id,
            name="Updated Name",
            description="New description",
        )
        
        assert updated.name == "Updated Name"
        assert updated.description == "New description"
        assert updated.updated_at > policy.created_at

    @pytest.mark.asyncio
    async def test_update_nonexistent_policy(self, policy_store):
        """Test updating a non-existent policy raises error."""
        with pytest.raises(ValueError, match="Policy not found"):
            await policy_store.update_policy("nonexistent-id", name="New Name")

    @pytest.mark.asyncio
    async def test_delete_policy(self, policy_store):
        """Test deleting a policy."""
        policy = await policy_store.create_policy(name="To Delete")
        
        await policy_store.delete_policy(policy.id)
        
        result = await policy_store.get_policy(policy.id)
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_nonexistent_policy(self, policy_store):
        """Test deleting a non-existent policy raises error."""
        with pytest.raises(ValueError, match="Policy not found"):
            await policy_store.delete_policy("nonexistent-id")

    @pytest.mark.asyncio
    async def test_list_policies(self, policy_store):
        """Test listing all policies."""
        await policy_store.create_policy(name="Policy 1")
        await policy_store.create_policy(name="Policy 2")
        await policy_store.create_policy(name="Policy 3")
        
        policies = await policy_store.list_policies()
        
        assert len(policies) == 3
        names = {p.name for p in policies}
        assert names == {"Policy 1", "Policy 2", "Policy 3"}

    @pytest.mark.asyncio
    async def test_list_policies_empty(self, policy_store):
        """Test listing policies when none exist."""
        policies = await policy_store.list_policies()
        assert policies == []



class TestDocumentManagement:
    """Tests for document management operations."""

    @pytest.mark.asyncio
    async def test_add_document(self, policy_store):
        """Test adding a document to a policy."""
        policy = await policy_store.create_policy(name="Doc Test")
        
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="Rule 1: Only full-time employees get vacation.",
        )
        
        assert document.id is not None
        assert document.filename == "rules.txt"
        assert document.format == "txt"
        assert document.content == "Rule 1: Only full-time employees get vacation."
        assert document.checksum is not None

    @pytest.mark.asyncio
    async def test_add_markdown_document(self, policy_store):
        """Test adding a markdown document."""
        policy = await policy_store.create_policy(name="MD Test")
        
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.md",
            content="# Rules\n\n- Rule 1",
        )
        
        assert document.format == "markdown"

    @pytest.mark.asyncio
    async def test_add_document_to_nonexistent_policy(self, policy_store):
        """Test adding document to non-existent policy raises error."""
        with pytest.raises(ValueError, match="Policy not found"):
            await policy_store.add_document(
                policy_id="nonexistent",
                filename="test.txt",
                content="content",
            )

    @pytest.mark.asyncio
    async def test_update_document(self, policy_store):
        """Test updating a document's content."""
        policy = await policy_store.create_policy(name="Update Doc Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="Original content",
        )
        
        updated = await policy_store.update_document(
            policy_id=policy.id,
            document_id=document.id,
            content="Updated content",
        )
        
        assert updated.content == "Updated content"
        assert updated.checksum != document.checksum

    @pytest.mark.asyncio
    async def test_update_nonexistent_document(self, policy_store):
        """Test updating non-existent document raises error."""
        policy = await policy_store.create_policy(name="Test")
        
        with pytest.raises(ValueError, match="Document not found"):
            await policy_store.update_document(
                policy_id=policy.id,
                document_id="nonexistent",
                content="content",
            )

    @pytest.mark.asyncio
    async def test_delete_document(self, policy_store):
        """Test deleting a document."""
        policy = await policy_store.create_policy(name="Delete Doc Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="content",
        )
        
        await policy_store.delete_document(policy.id, document.id)
        
        # Verify document is removed from policy
        updated_policy = await policy_store.get_policy(policy.id)
        assert len(updated_policy.documents) == 0


class TestRuleManagement:
    """Tests for rule storage and querying (Requirements 7.1-7.5)."""

    @pytest.mark.asyncio
    async def test_store_rule(self, policy_store, sample_rule):
        """
        Test storing a rule with SMT-LIB representation.
        
        Requirement 7.1: WHEN 新规则被添加到PolicyStore 
        THEN PolicyStore SHALL 持久化存储该规则的SMT-LIB表示
        """
        policy = await policy_store.create_policy(name="Rule Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        smt_code = "(assert (=> (= employee_type full_time) (> vacation_days 10)))"
        stored = await policy_store.store_rule(
            policy_id=policy.id,
            document_id=document.id,
            rule=sample_rule,
            smt_code=smt_code,
        )
        
        assert stored.id == sample_rule.id
        assert stored.policy_id == policy.id
        assert stored.document_id == document.id
        assert stored.smt_code == smt_code
        assert stored.rule.source_text == sample_rule.source_text

    @pytest.mark.asyncio
    async def test_get_rules_by_policy(self, policy_store, sample_rule):
        """
        Test retrieving all rules for a policy.
        
        Requirement 7.2: WHEN 用户请求查看已存储的规则 
        THEN PolicyStore SHALL 返回所有规则的列表
        """
        policy = await policy_store.create_policy(name="Rules List Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        # Store multiple rules
        rule1 = sample_rule.model_copy(update={"id": "rule-001"})
        rule2 = sample_rule.model_copy(update={"id": "rule-002"})
        
        await policy_store.store_rule(policy.id, document.id, rule1, "smt1")
        await policy_store.store_rule(policy.id, document.id, rule2, "smt2")
        
        rules = await policy_store.get_rules_by_policy(policy.id)
        
        assert len(rules) == 2
        rule_ids = {r.id for r in rules}
        assert rule_ids == {"rule-001", "rule-002"}

    @pytest.mark.asyncio
    async def test_delete_rule(self, policy_store, sample_rule):
        """
        Test deleting a specific rule.
        
        Requirement 7.3: WHEN 用户请求删除特定规则 
        THEN PolicyStore SHALL 移除该规则并更新存储
        """
        policy = await policy_store.create_policy(name="Delete Rule Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        await policy_store.store_rule(policy.id, document.id, sample_rule, "smt")
        
        # Verify rule exists
        rules_before = await policy_store.get_rules_by_policy(policy.id)
        assert len(rules_before) == 1
        
        # Delete rule
        await policy_store.delete_rule(sample_rule.id)
        
        # Verify rule is deleted
        rules_after = await policy_store.get_rules_by_policy(policy.id)
        assert len(rules_after) == 0

    @pytest.mark.asyncio
    async def test_delete_nonexistent_rule(self, policy_store):
        """Test deleting non-existent rule raises error."""
        with pytest.raises(ValueError, match="Rule not found"):
            await policy_store.delete_rule("nonexistent-rule")

    @pytest.mark.asyncio
    async def test_clear_policy_rules(self, policy_store, sample_rule, sample_variable):
        """
        Test clearing all rules and variables for a policy.
        
        Requirement 7.4: WHEN 用户请求清空策略规则 
        THEN PolicyStore SHALL 删除所有已存储的规则和变量
        """
        policy = await policy_store.create_policy(name="Clear Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        # Store rules and variables
        await policy_store.store_rule(policy.id, document.id, sample_rule, "smt")
        await policy_store.store_variable(policy.id, document.id, sample_variable, "smt")
        
        # Verify they exist
        rules_before = await policy_store.get_rules_by_policy(policy.id)
        vars_before = await policy_store.get_variables_by_policy(policy.id)
        assert len(rules_before) == 1
        assert len(vars_before) == 1
        
        # Clear all
        await policy_store.clear_policy_rules(policy.id)
        
        # Verify all cleared
        rules_after = await policy_store.get_rules_by_policy(policy.id)
        vars_after = await policy_store.get_variables_by_policy(policy.id)
        assert len(rules_after) == 0
        assert len(vars_after) == 0

    @pytest.mark.asyncio
    async def test_get_rules_by_document(self, policy_store, sample_rule):
        """
        Test querying rules by document source.
        
        Requirement 7.5: THE PolicyStore SHALL 支持按文档来源查询规则
        """
        policy = await policy_store.create_policy(name="Doc Query Test")
        doc1 = await policy_store.add_document(
            policy_id=policy.id,
            filename="doc1.txt",
            content="test1",
        )
        doc2 = await policy_store.add_document(
            policy_id=policy.id,
            filename="doc2.txt",
            content="test2",
        )
        
        # Store rules from different documents
        rule1 = sample_rule.model_copy(update={"id": "rule-from-doc1"})
        rule2 = sample_rule.model_copy(update={"id": "rule-from-doc2"})
        
        await policy_store.store_rule(policy.id, doc1.id, rule1, "smt1")
        await policy_store.store_rule(policy.id, doc2.id, rule2, "smt2")
        
        # Query by document
        rules_doc1 = await policy_store.get_rules_by_document(doc1.id)
        rules_doc2 = await policy_store.get_rules_by_document(doc2.id)
        
        assert len(rules_doc1) == 1
        assert rules_doc1[0].id == "rule-from-doc1"
        
        assert len(rules_doc2) == 1
        assert rules_doc2[0].id == "rule-from-doc2"



class TestVariableManagement:
    """Tests for variable storage and querying."""

    @pytest.mark.asyncio
    async def test_store_variable(self, policy_store, sample_variable):
        """Test storing a variable with SMT-LIB representation."""
        policy = await policy_store.create_policy(name="Var Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="vars.txt",
            content="test",
        )
        
        smt_code = "(declare-const employee_type EmployeeType)"
        stored = await policy_store.store_variable(
            policy_id=policy.id,
            document_id=document.id,
            variable=sample_variable,
            smt_code=smt_code,
        )
        
        assert stored.id == sample_variable.id
        assert stored.policy_id == policy.id
        assert stored.document_id == document.id
        assert stored.smt_code == smt_code

    @pytest.mark.asyncio
    async def test_get_variables_by_policy(self, policy_store, sample_variable):
        """Test retrieving all variables for a policy."""
        policy = await policy_store.create_policy(name="Vars List Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="vars.txt",
            content="test",
        )
        
        var1 = sample_variable.model_copy(update={"id": "var-001", "name": "var1"})
        var2 = sample_variable.model_copy(update={"id": "var-002", "name": "var2"})
        
        await policy_store.store_variable(policy.id, document.id, var1, "smt1")
        await policy_store.store_variable(policy.id, document.id, var2, "smt2")
        
        variables = await policy_store.get_variables_by_policy(policy.id)
        
        assert len(variables) == 2
        var_ids = {v.id for v in variables}
        assert var_ids == {"var-001", "var-002"}

    @pytest.mark.asyncio
    async def test_get_variables_by_document(self, policy_store, sample_variable):
        """Test querying variables by document source."""
        policy = await policy_store.create_policy(name="Var Doc Query Test")
        doc1 = await policy_store.add_document(
            policy_id=policy.id,
            filename="doc1.txt",
            content="test1",
        )
        doc2 = await policy_store.add_document(
            policy_id=policy.id,
            filename="doc2.txt",
            content="test2",
        )
        
        var1 = sample_variable.model_copy(update={"id": "var-from-doc1"})
        var2 = sample_variable.model_copy(update={"id": "var-from-doc2"})
        
        await policy_store.store_variable(policy.id, doc1.id, var1, "smt1")
        await policy_store.store_variable(policy.id, doc2.id, var2, "smt2")
        
        vars_doc1 = await policy_store.get_variables_by_document(doc1.id)
        vars_doc2 = await policy_store.get_variables_by_document(doc2.id)
        
        assert len(vars_doc1) == 1
        assert vars_doc1[0].id == "var-from-doc1"
        
        assert len(vars_doc2) == 1
        assert vars_doc2[0].id == "var-from-doc2"

    @pytest.mark.asyncio
    async def test_delete_variable(self, policy_store, sample_variable):
        """Test deleting a specific variable."""
        policy = await policy_store.create_policy(name="Delete Var Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="vars.txt",
            content="test",
        )
        
        await policy_store.store_variable(policy.id, document.id, sample_variable, "smt")
        
        # Verify variable exists
        vars_before = await policy_store.get_variables_by_policy(policy.id)
        assert len(vars_before) == 1
        
        # Delete variable
        await policy_store.delete_variable(sample_variable.id)
        
        # Verify variable is deleted
        vars_after = await policy_store.get_variables_by_policy(policy.id)
        assert len(vars_after) == 0

    @pytest.mark.asyncio
    async def test_delete_nonexistent_variable(self, policy_store):
        """Test deleting non-existent variable raises error."""
        with pytest.raises(ValueError, match="Variable not found"):
            await policy_store.delete_variable("nonexistent-var")


class TestSMTCodeManagement:
    """Tests for SMT-LIB code management."""

    @pytest.mark.asyncio
    async def test_get_policy_smt(self, policy_store, sample_rule, sample_variable):
        """Test getting combined SMT-LIB code for a policy."""
        policy = await policy_store.create_policy(name="SMT Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        var_smt = "(declare-const employee_type EmployeeType)"
        rule_smt = "(assert (=> (= employee_type full_time) (> vacation_days 10)))"
        
        await policy_store.store_variable(policy.id, document.id, sample_variable, var_smt)
        await policy_store.store_rule(policy.id, document.id, sample_rule, rule_smt)
        
        smt_code = await policy_store.get_policy_smt(policy.id)
        
        assert var_smt in smt_code.declarations
        assert rule_smt in smt_code.assertions
        assert var_smt in smt_code.full_code
        assert rule_smt in smt_code.full_code

    @pytest.mark.asyncio
    async def test_get_policy_smt_empty(self, policy_store):
        """Test getting SMT code for policy with no rules/variables."""
        policy = await policy_store.create_policy(name="Empty SMT Test")
        
        smt_code = await policy_store.get_policy_smt(policy.id)
        
        assert smt_code.declarations == []
        assert smt_code.assertions == []

    @pytest.mark.asyncio
    async def test_get_policy_smt_nonexistent(self, policy_store):
        """Test getting SMT code for non-existent policy raises error."""
        with pytest.raises(ValueError, match="Policy not found"):
            await policy_store.get_policy_smt("nonexistent")


class TestCascadeDelete:
    """Tests for cascade delete operations."""

    @pytest.mark.asyncio
    async def test_delete_policy_cascades(self, policy_store, sample_rule, sample_variable):
        """Test that deleting a policy removes all associated data."""
        policy = await policy_store.create_policy(name="Cascade Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        await policy_store.store_rule(policy.id, document.id, sample_rule, "smt")
        await policy_store.store_variable(policy.id, document.id, sample_variable, "smt")
        
        # Delete policy
        await policy_store.delete_policy(policy.id)
        
        # Verify all data is gone
        assert await policy_store.get_policy(policy.id) is None
        
        # Rules and variables should not be found
        rules = await policy_store.get_rules_by_document(document.id)
        variables = await policy_store.get_variables_by_document(document.id)
        assert len(rules) == 0
        assert len(variables) == 0

    @pytest.mark.asyncio
    async def test_delete_document_cascades(self, policy_store, sample_rule, sample_variable):
        """Test that deleting a document removes associated rules and variables."""
        policy = await policy_store.create_policy(name="Doc Cascade Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        # Update rule and variable to reference this document
        rule = sample_rule.model_copy(
            update={"source_location": SourceLocation(
                document_id=document.id,
                section_index=0,
                line_number=1,
            )}
        )
        variable = sample_variable.model_copy(
            update={"source_location": SourceLocation(
                document_id=document.id,
                section_index=0,
                line_number=2,
            )}
        )
        
        await policy_store.store_rule(policy.id, document.id, rule, "smt")
        await policy_store.store_variable(policy.id, document.id, variable, "smt")
        
        # Verify they exist
        rules_before = await policy_store.get_rules_by_policy(policy.id)
        vars_before = await policy_store.get_variables_by_policy(policy.id)
        assert len(rules_before) == 1
        assert len(vars_before) == 1
        
        # Delete document
        await policy_store.delete_document(policy.id, document.id)
        
        # Verify rules and variables are deleted
        rules_after = await policy_store.get_rules_by_policy(policy.id)
        vars_after = await policy_store.get_variables_by_policy(policy.id)
        assert len(rules_after) == 0
        assert len(vars_after) == 0


class TestPersistence:
    """Tests for JSON file persistence."""

    @pytest.mark.asyncio
    async def test_policy_persists_across_instances(self, temp_data_dir):
        """Test that policies persist when creating new store instance."""
        # Create policy with first store instance
        store1 = PolicyStore(data_dir=temp_data_dir)
        policy = await store1.create_policy(name="Persistent Policy")
        
        # Create new store instance and verify policy exists
        store2 = PolicyStore(data_dir=temp_data_dir)
        retrieved = await store2.get_policy(policy.id)
        
        assert retrieved is not None
        assert retrieved.name == "Persistent Policy"

    @pytest.mark.asyncio
    async def test_rules_persist_across_instances(self, temp_data_dir, sample_rule):
        """Test that rules persist when creating new store instance."""
        store1 = PolicyStore(data_dir=temp_data_dir)
        policy = await store1.create_policy(name="Rule Persist Test")
        document = await store1.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        await store1.store_rule(policy.id, document.id, sample_rule, "smt")
        
        # Create new store instance and verify rule exists
        store2 = PolicyStore(data_dir=temp_data_dir)
        rules = await store2.get_rules_by_policy(policy.id)
        
        assert len(rules) == 1
        assert rules[0].id == sample_rule.id

    @pytest.mark.asyncio
    async def test_combined_smt_file_created(self, policy_store, sample_rule, sample_variable):
        """Test that combined.smt2 file is created and updated."""
        policy = await policy_store.create_policy(name="SMT File Test")
        document = await policy_store.add_document(
            policy_id=policy.id,
            filename="rules.txt",
            content="test",
        )
        
        await policy_store.store_variable(policy.id, document.id, sample_variable, "var_smt")
        await policy_store.store_rule(policy.id, document.id, sample_rule, "rule_smt")
        
        # Check combined.smt2 file exists
        combined_path = Path(policy_store.data_dir) / "policies" / policy.id / "combined.smt2"
        assert combined_path.exists()
        
        content = combined_path.read_text()
        assert "var_smt" in content
        assert "rule_smt" in content
