"""
PolicyService - 策略服务

This module implements the PolicyService class for managing automated reasoning policies,
coordinating document parsing, rule extraction, variable extraction, and SMT conversion.

Requirements:
- 8.1: WHEN 用户创建新的Reasoning_Policy THEN 系统 SHALL 生成唯一的策略标识符并初始化空策略
- 8.2: WHEN 用户为策略添加Policy_Document THEN 系统 SHALL 解析文档并将规则添加到该策略
- 8.3: WHEN 用户更新策略中的文档 THEN 系统 SHALL 重新解析并更新对应的规则
- 8.4: WHEN 用户删除策略 THEN 系统 SHALL 移除策略及其所有关联的规则和文档
- 8.5: THE Reasoning_Policy SHALL 支持设置策略名称和描述信息
- 8.6: THE Reasoning_Policy SHALL 记录创建时间和最后更新时间
- 8.7: WHEN 用户列出所有策略 THEN 系统 SHALL 返回策略列表及其基本信息
"""

import logging
from typing import List, Optional

from src.core.document_parser import DocumentParser, DocumentParseError

# Configure logger for this module
logger = logging.getLogger(__name__)
from src.core.models import (
    AddDocumentRequest,
    CreatePolicyRequest,
    Policy,
    StoredRule,
    StoredVariable,
)
from src.core.rule_extractor import RuleExtractor
from src.core.smt_converter import SMTConverter
from src.core.variable_extractor import VariableExtractor
from src.storage.policy_store import PolicyStore


class PolicyServiceError(Exception):
    """Exception raised when policy service operations fail."""

    def __init__(self, message: str, error_code: str):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)


class PolicyService:
    """
    Service for managing automated reasoning policies.
    
    Coordinates document parsing, rule extraction, variable extraction,
    and SMT conversion to create and manage policies.
    """

    def __init__(
        self,
        policy_store: Optional[PolicyStore] = None,
        document_parser: Optional[DocumentParser] = None,
        rule_extractor: Optional[RuleExtractor] = None,
        variable_extractor: Optional[VariableExtractor] = None,
        smt_converter: Optional[SMTConverter] = None,
    ):
        """
        Initialize PolicyService with dependencies.
        
        Args:
            policy_store: PolicyStore instance (creates default if None)
            document_parser: DocumentParser instance (creates default if None)
            rule_extractor: RuleExtractor instance (creates default if None)
            variable_extractor: VariableExtractor instance (creates default if None)
            smt_converter: SMTConverter instance (creates default if None)
        """
        self.policy_store = policy_store or PolicyStore()
        self.document_parser = document_parser or DocumentParser()
        self.rule_extractor = rule_extractor or RuleExtractor()
        self.variable_extractor = variable_extractor or VariableExtractor()
        self.smt_converter = smt_converter or SMTConverter()

    async def create_policy(self, request: CreatePolicyRequest) -> Policy:
        """
        Create a new policy.
        
        Requirement 8.1: WHEN 用户创建新的Reasoning_Policy 
        THEN 系统 SHALL 生成唯一的策略标识符并初始化空策略
        
        Requirement 8.5: THE Reasoning_Policy SHALL 支持设置策略名称和描述信息
        
        Requirement 8.6: THE Reasoning_Policy SHALL 记录创建时间和最后更新时间
        
        Args:
            request: CreatePolicyRequest with name and optional description
            
        Returns:
            Created Policy object with unique ID and timestamps
        """
        logger.info(f"Creating policy: name='{request.name}'")
        
        if not request.name or not request.name.strip():
            logger.warning("Policy creation failed: empty name")
            raise PolicyServiceError(
                "Policy name cannot be empty",
                "POLICY_NAME_EMPTY",
            )
        
        policy = await self.policy_store.create_policy(
            name=request.name.strip(),
            description=request.description,
        )
        
        logger.info(f"Policy created successfully: id={policy.id}, name='{policy.name}'")
        return policy

    async def add_document(self, request: AddDocumentRequest) -> Policy:
        """
        Add a document to a policy.
        
        Coordinates parsing, rule extraction, variable extraction, and SMT conversion.
        
        Requirement 8.2: WHEN 用户为策略添加Policy_Document 
        THEN 系统 SHALL 解析文档并将规则添加到该策略
        
        Args:
            request: AddDocumentRequest with policy_id, content, and filename
            
        Returns:
            Updated Policy object
            
        Raises:
            PolicyServiceError: If policy not found or document parsing fails
        """
        logger.info(f"Adding document to policy: policy_id={request.policy_id}, filename='{request.filename}'")
        logger.debug(f"Document content length: {len(request.content)} characters")
        
        # Verify policy exists
        policy = await self.policy_store.get_policy(request.policy_id)
        if policy is None:
            logger.error(f"Policy not found: {request.policy_id}")
            raise PolicyServiceError(
                f"Policy not found: {request.policy_id}",
                "POLICY_NOT_FOUND",
            )
        
        # Parse the document
        try:
            logger.debug(f"Parsing document: {request.filename}")
            parsed_doc = self.document_parser.parse(request.content, request.filename)
            logger.info(f"Document parsed: {len(parsed_doc.sections)} sections")
        except DocumentParseError as e:
            logger.error(f"Document parse error: {e.error_code} - {e.message}")
            raise PolicyServiceError(e.message, e.error_code)
        
        # Add document to policy store
        policy_document = await self.policy_store.add_document(
            policy_id=request.policy_id,
            filename=request.filename,
            content=request.content,
        )
        logger.debug(f"Document stored: id={policy_document.id}")
        
        # Extract rules from parsed document
        logger.debug("Extracting rules from document")
        rule_result = self.rule_extractor.extract_rules(parsed_doc)
        logger.info(f"Rules extracted: {len(rule_result.rules)} rules, {len(rule_result.warnings)} warnings")
        
        # Extract variables from parsed document
        logger.debug("Extracting variables from document")
        variable_result = self.variable_extractor.extract_variables(parsed_doc)
        logger.info(f"Variables extracted: {len(variable_result.variables)} variables")
        
        # Convert variables to SMT and store them
        for variable in variable_result.variables:
            logger.debug(f"Converting variable to SMT: {variable.name} ({variable.type.value})")
            smt_code = self.smt_converter.convert_variable(variable)
            await self.policy_store.store_variable(
                policy_id=request.policy_id,
                document_id=policy_document.id,
                variable=variable,
                smt_code=smt_code,
            )
        
        # Convert rules to SMT and store them
        for rule in rule_result.rules:
            logger.debug(f"Converting rule to SMT: {rule.type.value} - {rule.source_text[:50]}...")
            smt_code = self.smt_converter.convert_rule(rule, variable_result.variables)
            await self.policy_store.store_rule(
                policy_id=request.policy_id,
                document_id=policy_document.id,
                rule=rule,
                smt_code=smt_code,
            )
        
        # Return updated policy
        updated_policy = await self.policy_store.get_policy(request.policy_id)
        logger.info(f"Document added successfully: policy now has {len(updated_policy.documents)} documents")
        return updated_policy

    async def update_document(
        self,
        policy_id: str,
        document_id: str,
        content: str,
    ) -> Policy:
        """
        Update a document in a policy.
        
        Re-parses the document and updates associated rules and variables.
        
        Requirement 8.3: WHEN 用户更新策略中的文档 
        THEN 系统 SHALL 重新解析并更新对应的规则
        
        Args:
            policy_id: Policy ID
            document_id: Document ID to update
            content: New document content
            
        Returns:
            Updated Policy object
            
        Raises:
            PolicyServiceError: If policy or document not found
        """
        # Verify policy exists
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(
                f"Policy not found: {policy_id}",
                "POLICY_NOT_FOUND",
            )
        
        # Find the document to get filename
        document = None
        for doc in policy.documents:
            if doc.id == document_id:
                document = doc
                break
        
        if document is None:
            raise PolicyServiceError(
                f"Document not found: {document_id}",
                "POLICY_DOC_NOT_FOUND",
            )
        
        # Parse the new content
        try:
            parsed_doc = self.document_parser.parse(content, document.filename)
        except DocumentParseError as e:
            raise PolicyServiceError(e.message, e.error_code)
        
        # Delete existing rules and variables for this document
        existing_rules = await self.policy_store.get_rules_by_document(document_id)
        for rule in existing_rules:
            await self.policy_store.delete_rule(rule.id)
        
        existing_variables = await self.policy_store.get_variables_by_document(document_id)
        for variable in existing_variables:
            await self.policy_store.delete_variable(variable.id)
        
        # Update document content
        await self.policy_store.update_document(policy_id, document_id, content)
        
        # Extract new rules and variables
        rule_result = self.rule_extractor.extract_rules(parsed_doc)
        variable_result = self.variable_extractor.extract_variables(parsed_doc)
        
        # Convert and store new variables
        for variable in variable_result.variables:
            smt_code = self.smt_converter.convert_variable(variable)
            await self.policy_store.store_variable(
                policy_id=policy_id,
                document_id=document_id,
                variable=variable,
                smt_code=smt_code,
            )
        
        # Convert and store new rules
        for rule in rule_result.rules:
            smt_code = self.smt_converter.convert_rule(rule, variable_result.variables)
            await self.policy_store.store_rule(
                policy_id=policy_id,
                document_id=document_id,
                rule=rule,
                smt_code=smt_code,
            )
        
        # Return updated policy
        return await self.policy_store.get_policy(policy_id)

    async def delete_policy(self, policy_id: str) -> None:
        """
        Delete a policy and all associated data.
        
        Requirement 8.4: WHEN 用户删除策略 
        THEN 系统 SHALL 移除策略及其所有关联的规则和文档
        
        Args:
            policy_id: Policy ID to delete
            
        Raises:
            PolicyServiceError: If policy not found
        """
        logger.info(f"Deleting policy: id={policy_id}")
        
        # Verify policy exists
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            logger.error(f"Policy not found for deletion: {policy_id}")
            raise PolicyServiceError(
                f"Policy not found: {policy_id}",
                "POLICY_NOT_FOUND",
            )
        
        # Delete policy (cascade deletes all associated data)
        await self.policy_store.delete_policy(policy_id)
        logger.info(f"Policy deleted successfully: id={policy_id}, name='{policy.name}'")

    async def get_policy(self, policy_id: str) -> Policy:
        """
        Get a policy by ID.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            Policy object
            
        Raises:
            PolicyServiceError: If policy not found
        """
        logger.debug(f"Getting policy: id={policy_id}")
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            logger.warning(f"Policy not found: {policy_id}")
            raise PolicyServiceError(
                f"Policy not found: {policy_id}",
                "POLICY_NOT_FOUND",
            )
        logger.debug(f"Policy retrieved: name='{policy.name}', documents={len(policy.documents)}")
        return policy

    async def list_policies(self) -> List[Policy]:
        """
        List all policies.
        
        Requirement 8.7: WHEN 用户列出所有策略 
        THEN 系统 SHALL 返回策略列表及其基本信息
        
        Returns:
            List of Policy objects with basic information
        """
        logger.debug("Listing all policies")
        policies = await self.policy_store.list_policies()
        logger.info(f"Listed {len(policies)} policies")
        return policies

    async def get_policy_rules(self, policy_id: str) -> List[StoredRule]:
        """
        Get all rules for a policy in human-readable format.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            List of StoredRule objects
            
        Raises:
            PolicyServiceError: If policy not found
        """
        # Verify policy exists
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(
                f"Policy not found: {policy_id}",
                "POLICY_NOT_FOUND",
            )
        
        return await self.policy_store.get_rules_by_policy(policy_id)

    async def get_policy_variables(self, policy_id: str) -> List[StoredVariable]:
        """
        Get all variables for a policy.
        
        Args:
            policy_id: Policy ID
            
        Returns:
            List of StoredVariable objects
            
        Raises:
            PolicyServiceError: If policy not found
        """
        # Verify policy exists
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(
                f"Policy not found: {policy_id}",
                "POLICY_NOT_FOUND",
            )
        
        return await self.policy_store.get_variables_by_policy(policy_id)
