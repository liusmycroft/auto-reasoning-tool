"""
Document Parser for SMT Guardrails.

This module provides functionality to parse txt and markdown documents,
extracting content and structure information for further processing.
"""

import hashlib
import re
import uuid
from datetime import datetime
from typing import ClassVar, List

from src.core.models import DocumentMetadata, DocumentSection, ParsedDocument


class DocumentParseError(Exception):
    """Exception raised when document parsing fails."""

    def __init__(self, message: str, error_code: str):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)


class DocumentParser:
    """
    Parser for txt and markdown documents.
    
    Extracts content and structure information from documents,
    supporting both plain text and markdown formats.
    """

    SUPPORTED_FORMATS: ClassVar[List[str]] = ["txt", "md", "markdown"]

    def __init__(self):
        """Initialize the DocumentParser."""
        pass

    def get_supported_formats(self) -> List[str]:
        """
        Get the list of supported file formats.
        
        Returns:
            List of supported format extensions.
        """
        return self.SUPPORTED_FORMATS.copy()

    def validate_format(self, filename: str) -> bool:
        """
        Validate if the file format is supported.
        
        Args:
            filename: The name of the file to validate.
            
        Returns:
            True if the format is supported, False otherwise.
        """
        if not filename:
            return False
        
        # Extract extension from filename
        parts = filename.rsplit(".", 1)
        if len(parts) < 2:
            return False
        
        extension = parts[1].lower()
        return extension in self.SUPPORTED_FORMATS

    def _get_format_from_filename(self, filename: str) -> str:
        """
        Extract and normalize the format from filename.
        
        Args:
            filename: The filename to extract format from.
            
        Returns:
            Normalized format string ('txt' or 'markdown').
        """
        parts = filename.rsplit(".", 1)
        if len(parts) < 2:
            return "txt"
        
        extension = parts[1].lower()
        if extension in ["md", "markdown"]:
            return "markdown"
        return "txt"

    def _calculate_checksum(self, content: str) -> str:
        """
        Calculate MD5 checksum of content.
        
        Args:
            content: The content to calculate checksum for.
            
        Returns:
            MD5 checksum as hex string.
        """
        return hashlib.md5(content.encode("utf-8")).hexdigest()

    def _parse_markdown_sections(self, content: str) -> List[DocumentSection]:
        """
        Parse markdown content into sections based on headings.
        
        Args:
            content: The markdown content to parse.
            
        Returns:
            List of DocumentSection objects.
        """
        sections: List[DocumentSection] = []
        
        # Split content by lines
        lines = content.split("\n")
        
        current_title = ""
        current_level = 0
        current_content_lines: List[str] = []
        
        # Regex pattern for markdown headings (# to ######)
        heading_pattern = re.compile(r"^(#{1,6})\s+(.+)$")
        
        for line in lines:
            match = heading_pattern.match(line)
            
            if match:
                # Save previous section if it has content
                if current_content_lines or current_title:
                    sections.append(
                        DocumentSection(
                            title=current_title,
                            content="\n".join(current_content_lines).strip(),
                            level=current_level,
                        )
                    )
                
                # Start new section
                current_level = len(match.group(1))
                current_title = match.group(2).strip()
                current_content_lines = []
            else:
                current_content_lines.append(line)
        
        # Add the last section
        if current_content_lines or current_title:
            sections.append(
                DocumentSection(
                    title=current_title,
                    content="\n".join(current_content_lines).strip(),
                    level=current_level,
                )
            )
        
        # If no sections were created (no headings), create one section with all content
        if not sections and content.strip():
            sections.append(
                DocumentSection(
                    title="",
                    content=content.strip(),
                    level=0,
                )
            )
        
        return sections

    def _parse_txt_sections(self, content: str) -> List[DocumentSection]:
        """
        Parse plain text content into a single section.
        
        Args:
            content: The text content to parse.
            
        Returns:
            List containing a single DocumentSection.
        """
        if not content.strip():
            return []
        
        return [
            DocumentSection(
                title="",
                content=content.strip(),
                level=0,
            )
        ]

    def parse(self, content: str, filename: str) -> ParsedDocument:
        """
        Parse document content.
        
        Args:
            content: The document content to parse.
            filename: The name of the file being parsed.
            
        Returns:
            ParsedDocument containing the parsed content and metadata.
            
        Raises:
            DocumentParseError: If the document cannot be parsed.
        """
        # Validate format
        if not self.validate_format(filename):
            supported = ", ".join(self.SUPPORTED_FORMATS)
            raise DocumentParseError(
                f"Unsupported file format. Supported formats: {supported}",
                "DOC_UNSUPPORTED_FORMAT",
            )
        
        # Check for empty content
        if not content or not content.strip():
            raise DocumentParseError(
                "Document content cannot be empty",
                "DOC_EMPTY_CONTENT",
            )
        
        # Determine format
        doc_format = self._get_format_from_filename(filename)
        
        # Parse sections based on format
        if doc_format == "markdown":
            sections = self._parse_markdown_sections(content)
        else:
            sections = self._parse_txt_sections(content)
        
        # Create metadata
        metadata = DocumentMetadata(
            size=len(content.encode("utf-8")),
            uploaded_at=datetime.now(),
            checksum=self._calculate_checksum(content),
        )
        
        # Generate document ID
        doc_id = str(uuid.uuid4())
        
        return ParsedDocument(
            id=doc_id,
            filename=filename,
            format=doc_format,
            content=content,
            sections=sections,
            metadata=metadata,
        )
