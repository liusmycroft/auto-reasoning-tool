"""
PolicyStore - 策略存储

This module implements the PolicyStore class for managing policies,
documents, rules, variables, and SMT-LIB code with JSON file persistence.

Requirements:
- 7.1: WHEN 新规则被添加到PolicyStore THEN PolicyStore SHALL 持久化存储该规则的SMT-LIB表示
- 7.2: WHEN 用户请求查看已存储的规则 THEN PolicyStore SHALL 返回所有规则的列表
- 7.3: WHEN 用户请求删除特定规则 THEN PolicyStore SHALL 移除该规则并更新存储
- 7.4: WHEN 用户请求清空策略规则 THEN PolicyStore SHALL 删除所有已存储的规则和变量
- 7.5: THE PolicyStore SHALL 支持按文档来源查询规则
"""

import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from src.core.models import (
    Policy,
    PolicyDocument,
    Rule,
    SMTCode,
    StoredRule,
    StoredVariable,
    Variable,
)


class PolicyStore:
    """
    Policy storage with JSON file persistence.
    
    Directory structure:
    data/
    ├── policies/
    │   ├── {policyId}/
    │   │   ├── policy.json          # Policy metadata
    │   │   ├── documents/
    │   │   │   ├── {docId}.json     # Document content and metadata
    │   │   │   └── ...
    │   │   ├── rules/
    │   │   │   ├── {ruleId}.json    # Rule and SMT code
    │   │   │   └── ...
    │   │   ├── variables/
    │   │   │   ├── {varId}.json     # Variable definition and SMT code
    │   │   │   └── ...
    │   │   ├── tests/
    │   │   │   ├── {testId}.json    # Test cases
    │   │   │   └── ...
    │   │   └── combined.smt2        # Combined SMT-LIB code
    │   └── ...
    """

    def __init__(self, data_dir: str = "data"):
        """
        Initialize PolicyStore with data directory.
        
        Args:
            data_dir: Base directory for data storage
        """
        self.data_dir = Path(data_dir)
        self.policies_dir = self.data_dir / "policies"
        self._ensure_directories()

    def _ensure_directories(self) -> None:
        """Ensure base directories exist."""
        self.policies_dir.mkdir(parents=True, exist_ok=True)

    def _get_policy_dir(self, policy_id: str) -> Path:
        """Get the directory path for a policy."""
        return self.policies_dir / policy_id

    def _get_documents_dir(self, policy_id: str) -> Path:
        """Get the documents directory for a policy."""
        return self._get_policy_dir(policy_id) / "documents"

    def _get_rules_dir(self, policy_id: str) -> Path:
        """Get the rules directory for a policy."""
        return self._get_policy_dir(policy_id) / "rules"

    def _get_variables_dir(self, policy_id: str) -> Path:
        """Get the variables directory for a policy."""
        return self._get_policy_dir(policy_id) / "variables"

    def _get_tests_dir(self, policy_id: str) -> Path:
        """Get the tests directory for a policy."""
        return self._get_policy_dir(policy_id) / "tests"

    def _generate_id(self) -> str:
        """Generate a unique ID."""
        return str(uuid.uuid4())

    def _compute_checksum(self, content: str) -> str:
        """Compute MD5 checksum of content."""
        return hashlib.md5(content.encode()).hexdigest()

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


    # =========================================================================
    # Policy Management
    # =========================================================================

    async def create_policy(
        self, name: str, description: Optional[str] = None
    ) -> Policy:
        """
        Create a new policy.
        
        Args:
            name: Policy name
            description: Optional policy description
            
        Returns:
            Created Policy object
        """
        policy_id = self._generate_id()
        now = datetime.now()
        
        policy = Policy(
            id=policy_id,
            name=name,
            description=description or "",
            documents=[],
            created_at=now,
            updated_at=now,
        )
        
        # Create policy directory structure
        policy_dir = self._get_policy_dir(policy_id)
        policy_dir.mkdir(parents=True, exist_ok=True)
        self._get_documents_dir(policy_id).mkdir(exist_ok=True)
        self._get_rules_dir(policy_id).mkdir(exist_ok=True)
        self._get_variables_dir(policy_id).mkdir(exist_ok=True)
        self._get_tests_dir(policy_id).mkdir(exist_ok=True)
        
        # Save policy metadata
        policy_path = policy_dir / "policy.json"
        self._write_json(policy_path, policy.model_dump())
        
        return policy

    async def get_policy(self, policy_id: str) -> Optional[Policy]:
        """
        Get a policy by ID.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            Policy object or None if not found
        """
        policy_path = self._get_policy_dir(policy_id) / "policy.json"
        
        if not policy_path.exists():
            return None
        
        data = self._read_json(policy_path)
        return Policy(**data)

    async def update_policy(
        self,
        policy_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Policy:
        """
        Update policy metadata.
        
        Args:
            policy_id: Policy ID
            name: New name (optional)
            description: New description (optional)
            
        Returns:
            Updated Policy object
            
        Raises:
            ValueError: If policy not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        if name is not None:
            policy.name = name
        if description is not None:
            policy.description = description
        policy.updated_at = datetime.now()
        
        # Save updated policy
        policy_path = self._get_policy_dir(policy_id) / "policy.json"
        self._write_json(policy_path, policy.model_dump())
        
        return policy

    async def delete_policy(self, policy_id: str) -> None:
        """
        Delete a policy and all associated data (cascade delete).
        
        Args:
            policy_id: Policy ID
            
        Raises:
            ValueError: If policy not found
        """
        policy_dir = self._get_policy_dir(policy_id)
        
        if not policy_dir.exists():
            raise ValueError(f"Policy not found: {policy_id}")
        
        # Remove entire policy directory (cascade delete)
        shutil.rmtree(policy_dir)

    async def list_policies(self) -> List[Policy]:
        """
        List all policies.
        
        Returns:
            List of Policy objects
        """
        policies = []
        
        if not self.policies_dir.exists():
            return policies
        
        for policy_dir in self.policies_dir.iterdir():
            if policy_dir.is_dir():
                policy_path = policy_dir / "policy.json"
                if policy_path.exists():
                    data = self._read_json(policy_path)
                    policies.append(Policy(**data))
        
        return policies


    # =========================================================================
    # Document Management
    # =========================================================================

    async def add_document(
        self, policy_id: str, filename: str, content: str
    ) -> PolicyDocument:
        """
        Add a document to a policy.
        
        Args:
            policy_id: Policy ID
            filename: Document filename
            content: Document content
            
        Returns:
            Created PolicyDocument object
            
        Raises:
            ValueError: If policy not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        document_id = self._generate_id()
        
        # Determine format from filename
        ext = filename.lower().split(".")[-1] if "." in filename else "txt"
        doc_format = "markdown" if ext in ("md", "markdown") else "txt"
        
        document = PolicyDocument(
            id=document_id,
            filename=filename,
            format=doc_format,
            content=content,
            checksum=self._compute_checksum(content),
            uploaded_at=datetime.now(),
        )
        
        # Save document
        doc_path = self._get_documents_dir(policy_id) / f"{document_id}.json"
        self._write_json(doc_path, document.model_dump())
        
        # Update policy with new document
        policy.documents.append(document)
        policy.updated_at = datetime.now()
        policy_path = self._get_policy_dir(policy_id) / "policy.json"
        self._write_json(policy_path, policy.model_dump())
        
        return document

    async def update_document(
        self, policy_id: str, document_id: str, content: str
    ) -> PolicyDocument:
        """
        Update a document's content.
        
        Args:
            policy_id: Policy ID
            document_id: Document ID
            content: New document content
            
        Returns:
            Updated PolicyDocument object
            
        Raises:
            ValueError: If policy or document not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        doc_path = self._get_documents_dir(policy_id) / f"{document_id}.json"
        if not doc_path.exists():
            raise ValueError(f"Document not found: {document_id}")
        
        # Load existing document
        data = self._read_json(doc_path)
        document = PolicyDocument(**data)
        
        # Update content and checksum
        document.content = content
        document.checksum = self._compute_checksum(content)
        
        # Save updated document
        self._write_json(doc_path, document.model_dump())
        
        # Update policy's document list
        for i, doc in enumerate(policy.documents):
            if doc.id == document_id:
                policy.documents[i] = document
                break
        policy.updated_at = datetime.now()
        policy_path = self._get_policy_dir(policy_id) / "policy.json"
        self._write_json(policy_path, policy.model_dump())
        
        return document

    async def delete_document(self, policy_id: str, document_id: str) -> None:
        """
        Delete a document and its associated rules and variables (cascade delete).
        
        Args:
            policy_id: Policy ID
            document_id: Document ID
            
        Raises:
            ValueError: If policy or document not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        doc_path = self._get_documents_dir(policy_id) / f"{document_id}.json"
        if not doc_path.exists():
            raise ValueError(f"Document not found: {document_id}")
        
        # Delete associated rules
        rules = await self.get_rules_by_document(document_id)
        for rule in rules:
            await self.delete_rule(rule.id)
        
        # Delete associated variables
        variables = await self.get_variables_by_document(document_id)
        for var in variables:
            await self.delete_variable(var.id)
        
        # Delete document file
        doc_path.unlink()
        
        # Update policy's document list
        policy.documents = [doc for doc in policy.documents if doc.id != document_id]
        policy.updated_at = datetime.now()
        policy_path = self._get_policy_dir(policy_id) / "policy.json"
        self._write_json(policy_path, policy.model_dump())
        
        # Regenerate combined SMT
        await self._regenerate_combined_smt(policy_id)


    # =========================================================================
    # Rule Management (Requirements 7.1, 7.2, 7.3, 7.4, 7.5)
    # =========================================================================

    async def store_rule(
        self, policy_id: str, document_id: str, rule: Rule, smt_code: str
    ) -> StoredRule:
        """
        Store a rule with its SMT-LIB representation.
        
        Requirement 7.1: WHEN 新规则被添加到PolicyStore 
        THEN PolicyStore SHALL 持久化存储该规则的SMT-LIB表示
        
        Args:
            policy_id: Policy ID
            document_id: Source document ID
            rule: Rule object
            smt_code: SMT-LIB code for the rule
            
        Returns:
            StoredRule object
            
        Raises:
            ValueError: If policy not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        stored_rule = StoredRule(
            id=rule.id,
            policy_id=policy_id,
            document_id=document_id,
            rule=rule,
            smt_code=smt_code,
            created_at=datetime.now(),
        )
        
        # Save rule
        rule_path = self._get_rules_dir(policy_id) / f"{rule.id}.json"
        self._write_json(rule_path, stored_rule.model_dump())
        
        # Regenerate combined SMT
        await self._regenerate_combined_smt(policy_id)
        
        return stored_rule

    async def get_rules_by_policy(self, policy_id: str) -> List[StoredRule]:
        """
        Get all rules for a policy.
        
        Requirement 7.2: WHEN 用户请求查看已存储的规则 
        THEN PolicyStore SHALL 返回所有规则的列表
        
        Args:
            policy_id: Policy ID
            
        Returns:
            List of StoredRule objects
        """
        rules = []
        rules_dir = self._get_rules_dir(policy_id)
        
        if not rules_dir.exists():
            return rules
        
        for rule_file in rules_dir.glob("*.json"):
            data = self._read_json(rule_file)
            rules.append(StoredRule(**data))
        
        return rules

    async def get_rules_by_document(self, document_id: str) -> List[StoredRule]:
        """
        Get all rules from a specific document.
        
        Requirement 7.5: THE PolicyStore SHALL 支持按文档来源查询规则
        
        Args:
            document_id: Document ID
            
        Returns:
            List of StoredRule objects from the document
        """
        rules = []
        
        # Search all policies for rules from this document
        for policy_dir in self.policies_dir.iterdir():
            if policy_dir.is_dir():
                rules_dir = policy_dir / "rules"
                if rules_dir.exists():
                    for rule_file in rules_dir.glob("*.json"):
                        data = self._read_json(rule_file)
                        if data.get("document_id") == document_id:
                            rules.append(StoredRule(**data))
        
        return rules

    async def delete_rule(self, rule_id: str) -> None:
        """
        Delete a specific rule.
        
        Requirement 7.3: WHEN 用户请求删除特定规则 
        THEN PolicyStore SHALL 移除该规则并更新存储
        
        Args:
            rule_id: Rule ID
            
        Raises:
            ValueError: If rule not found
        """
        # Search for the rule in all policies
        for policy_dir in self.policies_dir.iterdir():
            if policy_dir.is_dir():
                rule_path = policy_dir / "rules" / f"{rule_id}.json"
                if rule_path.exists():
                    # Get policy_id for regenerating SMT
                    policy_id = policy_dir.name
                    rule_path.unlink()
                    await self._regenerate_combined_smt(policy_id)
                    return
        
        raise ValueError(f"Rule not found: {rule_id}")

    async def clear_policy_rules(self, policy_id: str) -> None:
        """
        Clear all rules and variables for a policy.
        
        Requirement 7.4: WHEN 用户请求清空策略规则 
        THEN PolicyStore SHALL 删除所有已存储的规则和变量
        
        Args:
            policy_id: Policy ID
            
        Raises:
            ValueError: If policy not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        # Clear all rules
        rules_dir = self._get_rules_dir(policy_id)
        if rules_dir.exists():
            for rule_file in rules_dir.glob("*.json"):
                rule_file.unlink()
        
        # Clear all variables
        variables_dir = self._get_variables_dir(policy_id)
        if variables_dir.exists():
            for var_file in variables_dir.glob("*.json"):
                var_file.unlink()
        
        # Clear combined SMT file
        combined_path = self._get_policy_dir(policy_id) / "combined.smt2"
        if combined_path.exists():
            combined_path.unlink()


    # =========================================================================
    # Variable Management
    # =========================================================================

    async def store_variable(
        self, policy_id: str, document_id: str, variable: Variable, smt_code: str
    ) -> StoredVariable:
        """
        Store a variable with its SMT-LIB representation.
        
        Args:
            policy_id: Policy ID
            document_id: Source document ID
            variable: Variable object
            smt_code: SMT-LIB code for the variable
            
        Returns:
            StoredVariable object
            
        Raises:
            ValueError: If policy not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        stored_variable = StoredVariable(
            id=variable.id,
            policy_id=policy_id,
            document_id=document_id,
            variable=variable,
            smt_code=smt_code,
            created_at=datetime.now(),
        )
        
        # Save variable
        var_path = self._get_variables_dir(policy_id) / f"{variable.id}.json"
        self._write_json(var_path, stored_variable.model_dump())
        
        # Regenerate combined SMT
        await self._regenerate_combined_smt(policy_id)
        
        return stored_variable

    async def get_variables_by_policy(self, policy_id: str) -> List[StoredVariable]:
        """
        Get all variables for a policy.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            List of StoredVariable objects
        """
        variables = []
        variables_dir = self._get_variables_dir(policy_id)
        
        if not variables_dir.exists():
            return variables
        
        for var_file in variables_dir.glob("*.json"):
            data = self._read_json(var_file)
            variables.append(StoredVariable(**data))
        
        return variables

    async def get_variables_by_document(self, document_id: str) -> List[StoredVariable]:
        """
        Get all variables from a specific document.
        
        Args:
            document_id: Document ID
            
        Returns:
            List of StoredVariable objects from the document
        """
        variables = []
        
        # Search all policies for variables from this document
        for policy_dir in self.policies_dir.iterdir():
            if policy_dir.is_dir():
                variables_dir = policy_dir / "variables"
                if variables_dir.exists():
                    for var_file in variables_dir.glob("*.json"):
                        data = self._read_json(var_file)
                        if data.get("document_id") == document_id:
                            variables.append(StoredVariable(**data))
        
        return variables

    async def delete_variable(self, variable_id: str) -> None:
        """
        Delete a specific variable.
        
        Args:
            variable_id: Variable ID
            
        Raises:
            ValueError: If variable not found
        """
        # Search for the variable in all policies
        for policy_dir in self.policies_dir.iterdir():
            if policy_dir.is_dir():
                var_path = policy_dir / "variables" / f"{variable_id}.json"
                if var_path.exists():
                    # Get policy_id for regenerating SMT
                    policy_id = policy_dir.name
                    var_path.unlink()
                    await self._regenerate_combined_smt(policy_id)
                    return
        
        raise ValueError(f"Variable not found: {variable_id}")


    # =========================================================================
    # SMT-LIB Code Management
    # =========================================================================

    async def get_policy_smt(self, policy_id: str) -> SMTCode:
        """
        Get the complete SMT-LIB code for a policy.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            SMTCode object with combined declarations and assertions
            
        Raises:
            ValueError: If policy not found
        """
        policy = await self.get_policy(policy_id)
        if policy is None:
            raise ValueError(f"Policy not found: {policy_id}")
        
        # Try to read from combined.smt2 file
        combined_path = self._get_policy_dir(policy_id) / "combined.smt2"
        if combined_path.exists():
            with open(combined_path, "r", encoding="utf-8") as f:
                full_code = f.read()
        else:
            full_code = ""
        
        # Collect declarations and assertions from stored items
        declarations = []
        assertions = []
        
        # Get variable declarations
        variables = await self.get_variables_by_policy(policy_id)
        for stored_var in variables:
            if stored_var.smt_code:
                declarations.append(stored_var.smt_code)
        
        # Get rule assertions
        rules = await self.get_rules_by_policy(policy_id)
        for stored_rule in rules:
            if stored_rule.smt_code:
                assertions.append(stored_rule.smt_code)
        
        return SMTCode(
            declarations=declarations,
            assertions=assertions,
            full_code=full_code,
        )

    async def _regenerate_combined_smt(self, policy_id: str) -> None:
        """
        Regenerate the combined SMT-LIB file for a policy.
        
        Args:
            policy_id: Policy ID
        """
        policy_dir = self._get_policy_dir(policy_id)
        if not policy_dir.exists():
            return
        
        # Collect all SMT code
        lines = ["; Combined SMT-LIB code for policy", f"; Policy ID: {policy_id}", ""]
        
        # Add variable declarations
        variables = await self.get_variables_by_policy(policy_id)
        if variables:
            lines.append("; Variable declarations")
            for stored_var in variables:
                if stored_var.smt_code:
                    lines.append(stored_var.smt_code)
            lines.append("")
        
        # Add rule assertions
        rules = await self.get_rules_by_policy(policy_id)
        if rules:
            lines.append("; Rule assertions")
            for stored_rule in rules:
                if stored_rule.smt_code:
                    lines.append(stored_rule.smt_code)
            lines.append("")
        
        # Write combined file
        combined_path = policy_dir / "combined.smt2"
        with open(combined_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
