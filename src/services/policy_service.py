"""
PolicyService - 策略服务

This module implements the PolicyService class for managing automated reasoning policies,
coordinating document parsing, rule extraction, variable extraction, and SMT conversion.

Supports domain-specific regex configurations and LLM-based extraction.
"""

import logging
from typing import List, Optional

from src.core.document_parser import DocumentParser, DocumentParseError
from src.core.domain_config import DomainConfigLoader
from src.core.llm_extractor import ExtractionMode, LLMExtractor, LLMExtractorError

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
    Supports domain-specific configurations and LLM-based extraction.
    """

    def __init__(
        self,
        policy_store: Optional[PolicyStore] = None,
        document_parser: Optional[DocumentParser] = None,
        rule_extractor: Optional[RuleExtractor] = None,
        variable_extractor: Optional[VariableExtractor] = None,
        smt_converter: Optional[SMTConverter] = None,
        domain_config_loader: Optional[DomainConfigLoader] = None,
        llm_extractor: Optional[LLMExtractor] = None,
    ):
        self.policy_store = policy_store or PolicyStore()
        self.document_parser = document_parser or DocumentParser()
        self.smt_converter = smt_converter or SMTConverter()
        self._domain_config_loader = domain_config_loader or DomainConfigLoader()
        self._llm_extractor = llm_extractor or LLMExtractor()

        # These may be overridden per-request based on domain
        self._default_rule_extractor = rule_extractor
        self._default_variable_extractor = variable_extractor

    def _get_extractors(self, domain: str):
        """Get rule and variable extractors for a specific domain."""
        config = self._domain_config_loader.get_config(domain)
        rule_extractor = RuleExtractor(domain_config=config)
        variable_extractor = VariableExtractor(domain_config=config)
        return rule_extractor, variable_extractor

    def get_available_domains(self) -> list:
        """Get list of available domain configurations."""
        return self._domain_config_loader.list_domains()

    async def create_policy(self, request: CreatePolicyRequest) -> Policy:
        """Create a new policy."""
        logger.info(f"Creating policy: name='{request.name}'")

        if not request.name or not request.name.strip():
            logger.warning("Policy creation failed: empty name")
            raise PolicyServiceError("Policy name cannot be empty", "POLICY_NAME_EMPTY")

        policy = await self.policy_store.create_policy(
            name=request.name.strip(),
            description=request.description,
        )

        logger.info(f"Policy created successfully: id={policy.id}, name='{policy.name}'")
        return policy

    async def add_document(self, request: AddDocumentRequest) -> Policy:
        """
        Add a document to a policy.

        Supports three extraction modes:
        - regex_only: Use domain-specific or default regex patterns
        - llm_only: Use LLM (Alibaba Cloud Bailian) exclusively
        - regex_then_llm: Use regex first, then refine with LLM
        """
        logger.info(
            f"Adding document to policy: policy_id={request.policy_id}, "
            f"filename='{request.filename}', domain='{request.domain}', "
            f"extraction_mode='{request.extraction_mode}'"
        )

        # Verify policy exists
        policy = await self.policy_store.get_policy(request.policy_id)
        if policy is None:
            raise PolicyServiceError(f"Policy not found: {request.policy_id}", "POLICY_NOT_FOUND")

        # Parse the document
        try:
            parsed_doc = self.document_parser.parse(request.content, request.filename)
            logger.info(f"Document parsed: {len(parsed_doc.sections)} sections")
        except DocumentParseError as e:
            raise PolicyServiceError(e.message, e.error_code)

        # Add document to policy store
        policy_document = await self.policy_store.add_document(
            policy_id=request.policy_id,
            filename=request.filename,
            content=request.content,
        )

        # Determine extraction mode
        mode = request.extraction_mode
        domain = request.domain

        try:
            if mode == ExtractionMode.LLM_ONLY:
                unique_variables, rules = await self._extract_with_llm(parsed_doc)
            elif mode == ExtractionMode.REGEX_THEN_LLM:
                unique_variables, rules = await self._extract_regex_then_llm(parsed_doc, domain)
            else:
                # Default: regex_only
                unique_variables, rules = self._extract_with_regex(parsed_doc, domain)
        except LLMExtractorError as e:
            logger.error(f"LLM extraction failed: {e}")
            raise PolicyServiceError(f"LLM extraction failed: {e}", "LLM_EXTRACTION_ERROR")

        logger.info(f"Extraction complete: {len(unique_variables)} variables, {len(rules)} rules")

        # Convert variables to SMT and store them
        for variable in unique_variables:
            smt_code = self.smt_converter.convert_variable(variable)
            await self.policy_store.store_variable(
                policy_id=request.policy_id,
                document_id=policy_document.id,
                variable=variable,
                smt_code=smt_code,
            )

        # Convert rules to SMT and store them
        for rule in rules:
            smt_code = self.smt_converter.convert_rule(rule, unique_variables)
            await self.policy_store.store_rule(
                policy_id=request.policy_id,
                document_id=policy_document.id,
                rule=rule,
                smt_code=smt_code,
            )

        updated_policy = await self.policy_store.get_policy(request.policy_id)
        logger.info(f"Document added successfully: policy now has {len(updated_policy.documents)} documents")
        return updated_policy

    def _extract_with_regex(self, parsed_doc, domain: str):
        """Extract using regex patterns only."""
        rule_extractor, variable_extractor = self._get_extractors(domain)

        rule_result = rule_extractor.extract_rules(parsed_doc)
        extracted_vars_dict = rule_extractor.get_extracted_variables()
        variable_result = variable_extractor.extract_variables(parsed_doc)
        rule_vars = variable_extractor.extract_from_rule_extractor(extracted_vars_dict, parsed_doc.id)

        all_variables = variable_result.variables + rule_vars
        seen_names = set()
        unique_variables = []
        for var in all_variables:
            if var.name not in seen_names:
                seen_names.add(var.name)
                unique_variables.append(var)

        return unique_variables, rule_result.rules

    async def _extract_with_llm(self, parsed_doc):
        """Extract using LLM only."""
        var_result, rule_result = self._llm_extractor.extract(parsed_doc)
        return var_result.variables, rule_result.rules

    async def _extract_regex_then_llm(self, parsed_doc, domain: str):
        """Extract using regex first, then refine with LLM."""
        # Step 1: regex extraction
        regex_vars, regex_rules = self._extract_with_regex(parsed_doc, domain)

        # Step 2: pass to LLM for refinement
        var_result, rule_result = self._llm_extractor.extract(
            parsed_doc,
            regex_variables=regex_vars,
            regex_rules=regex_rules,
        )
        return var_result.variables, rule_result.rules

    async def update_document(
        self,
        policy_id: str,
        document_id: str,
        content: str,
        domain: str = "default",
        extraction_mode: str = "regex_only",
    ) -> Policy:
        """Update a document in a policy, re-extracting rules and variables."""
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(f"Policy not found: {policy_id}", "POLICY_NOT_FOUND")

        document = None
        for doc in policy.documents:
            if doc.id == document_id:
                document = doc
                break

        if document is None:
            raise PolicyServiceError(f"Document not found: {document_id}", "POLICY_DOC_NOT_FOUND")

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

        await self.policy_store.update_document(policy_id, document_id, content)

        # Extract using the specified mode
        mode = extraction_mode
        try:
            if mode == ExtractionMode.LLM_ONLY:
                unique_variables, rules = await self._extract_with_llm(parsed_doc)
            elif mode == ExtractionMode.REGEX_THEN_LLM:
                unique_variables, rules = await self._extract_regex_then_llm(parsed_doc, domain)
            else:
                unique_variables, rules = self._extract_with_regex(parsed_doc, domain)
        except LLMExtractorError as e:
            raise PolicyServiceError(f"LLM extraction failed: {e}", "LLM_EXTRACTION_ERROR")

        for variable in unique_variables:
            smt_code = self.smt_converter.convert_variable(variable)
            await self.policy_store.store_variable(
                policy_id=policy_id,
                document_id=document_id,
                variable=variable,
                smt_code=smt_code,
            )

        for rule in rules:
            smt_code = self.smt_converter.convert_rule(rule, unique_variables)
            await self.policy_store.store_rule(
                policy_id=policy_id,
                document_id=document_id,
                rule=rule,
                smt_code=smt_code,
            )

        return await self.policy_store.get_policy(policy_id)

    async def delete_policy(self, policy_id: str) -> None:
        """Delete a policy and all associated data."""
        logger.info(f"Deleting policy: id={policy_id}")
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(f"Policy not found: {policy_id}", "POLICY_NOT_FOUND")
        await self.policy_store.delete_policy(policy_id)
        logger.info(f"Policy deleted successfully: id={policy_id}")

    async def get_policy(self, policy_id: str) -> Policy:
        """Get a policy by ID."""
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(f"Policy not found: {policy_id}", "POLICY_NOT_FOUND")
        return policy

    async def list_policies(self) -> List[Policy]:
        """List all policies."""
        return await self.policy_store.list_policies()

    async def get_policy_rules(self, policy_id: str) -> List[StoredRule]:
        """Get all rules for a policy."""
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(f"Policy not found: {policy_id}", "POLICY_NOT_FOUND")
        return await self.policy_store.get_rules_by_policy(policy_id)

    async def get_policy_variables(self, policy_id: str) -> List[StoredVariable]:
        """Get all variables for a policy."""
        policy = await self.policy_store.get_policy(policy_id)
        if policy is None:
            raise PolicyServiceError(f"Policy not found: {policy_id}", "POLICY_NOT_FOUND")
        return await self.policy_store.get_variables_by_policy(policy_id)
