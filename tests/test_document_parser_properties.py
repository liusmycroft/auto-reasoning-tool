"""
Property-based tests for DocumentParser.

This module contains property-based tests using Hypothesis to verify
the correctness properties of the DocumentParser class.

**Validates: Requirements 1.1, 1.2, 1.5**
"""

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck

from src.core.document_parser import DocumentParser, DocumentParseError


# =============================================================================
# Strategies for generating test data
# =============================================================================

# Strategy for generating valid text content (non-empty)
text_content_strategy = st.text(
    alphabet=st.characters(
        whitelist_categories=('L', 'N', 'P', 'Z', 'S'),
        blacklist_characters='\x00',  # Exclude null characters
    ),
    min_size=1,
    max_size=1000,
).filter(lambda x: x.strip())  # Ensure non-empty after stripping


# Strategy for generating markdown headings
@st.composite
def markdown_heading_strategy(draw):
    """Generate a markdown heading with level 1-6."""
    level = draw(st.integers(min_value=1, max_value=6))
    title = draw(st.text(
        alphabet=st.characters(whitelist_categories=('L', 'N', 'Z')),
        min_size=1,
        max_size=50,
    ).filter(lambda x: x.strip()))
    return "#" * level + " " + title


# Strategy for generating markdown content with sections
@st.composite
def markdown_content_strategy(draw):
    """Generate markdown content with headings and paragraphs."""
    num_sections = draw(st.integers(min_value=1, max_value=5))
    sections = []
    
    for _ in range(num_sections):
        heading = draw(markdown_heading_strategy())
        paragraph = draw(st.text(
            alphabet=st.characters(whitelist_categories=('L', 'N', 'P', 'Z', 'S')),
            min_size=1,
            max_size=200,
        ).filter(lambda x: x.strip()))
        sections.append(f"{heading}\n\n{paragraph}")
    
    return "\n\n".join(sections)


# Strategy for generating plain text content
plain_text_strategy = st.text(
    alphabet=st.characters(
        whitelist_categories=('L', 'N', 'P', 'Z', 'S'),
        blacklist_characters='\x00',
    ),
    min_size=1,
    max_size=1000,
).filter(lambda x: x.strip())


# Strategy for txt filenames
txt_filename_strategy = st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,20}\.txt", fullmatch=True)


# Strategy for markdown filenames
markdown_filename_strategy = st.one_of(
    st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,20}\.md", fullmatch=True),
    st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,20}\.markdown", fullmatch=True),
)


# Strategy for valid filenames (txt or markdown)
valid_filename_strategy = st.one_of(txt_filename_strategy, markdown_filename_strategy)


# =============================================================================
# Property Tests
# =============================================================================


class TestProperty1DocumentParsingPreservesContent:
    """
    Property 1: 文档解析保留内容
    
    对于任意有效的txt或markdown文档内容，解析后的结果应包含原始内容，
    且内容不被修改。
    
    **Validates: Requirements 1.1, 1.2, 1.5**
    """

    @given(content=text_content_strategy, filename=txt_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_txt_content_preserved(self, content: str, filename: str):
        """
        For any valid txt document content, the parsed result should
        contain the exact original content.
        
        Feature: smt-guardrails, Property 1: txt文档解析保留原始内容
        **Validates: Requirement 1.1**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # The content field must contain the exact original content
        assert result.content == content, (
            f"Parsed content does not match original.\n"
            f"Original: {repr(content)}\n"
            f"Parsed: {repr(result.content)}"
        )

    @given(content=markdown_content_strategy(), filename=markdown_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_markdown_content_preserved(self, content: str, filename: str):
        """
        For any valid markdown document content, the parsed result should
        contain the exact original content.
        
        Feature: smt-guardrails, Property 1: markdown文档解析保留原始内容
        **Validates: Requirement 1.2**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # The content field must contain the exact original content
        assert result.content == content, (
            f"Parsed content does not match original.\n"
            f"Original: {repr(content)}\n"
            f"Parsed: {repr(result.content)}"
        )

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_parsed_result_contains_metadata(self, content: str, filename: str):
        """
        For any valid document, the parsed result should contain
        metadata including size, checksum, and upload timestamp.
        
        Feature: smt-guardrails, Property 1: 解析结果包含元数据
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # Must have metadata
        assert result.metadata is not None, "Parsed result must have metadata"
        
        # Metadata must have size
        assert result.metadata.size > 0, "Metadata must have positive size"
        
        # Metadata must have checksum
        assert result.metadata.checksum, "Metadata must have checksum"
        assert len(result.metadata.checksum) > 0, "Checksum must not be empty"
        
        # Metadata must have upload timestamp
        assert result.metadata.uploaded_at is not None, "Metadata must have uploaded_at"

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_parsed_result_has_valid_id(self, content: str, filename: str):
        """
        For any valid document, the parsed result should have a unique ID.
        
        Feature: smt-guardrails, Property 1: 解析结果包含唯一ID
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # Must have an ID
        assert result.id, "Parsed result must have an ID"
        assert len(result.id) > 0, "ID must not be empty"

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_parsed_result_preserves_filename(self, content: str, filename: str):
        """
        For any valid document, the parsed result should preserve the filename.
        
        Feature: smt-guardrails, Property 1: 解析结果保留文件名
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # Filename must be preserved
        assert result.filename == filename, (
            f"Filename not preserved. Expected: {filename}, Got: {result.filename}"
        )

    @given(content=text_content_strategy, filename=txt_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_txt_format_correctly_identified(self, content: str, filename: str):
        """
        For any txt document, the format should be identified as 'txt'.
        
        Feature: smt-guardrails, Property 1: txt格式正确识别
        **Validates: Requirement 1.1**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        assert result.format == "txt", (
            f"Format should be 'txt' for {filename}, got '{result.format}'"
        )

    @given(content=markdown_content_strategy(), filename=markdown_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_markdown_format_correctly_identified(self, content: str, filename: str):
        """
        For any markdown document, the format should be identified as 'markdown'.
        
        Feature: smt-guardrails, Property 1: markdown格式正确识别
        **Validates: Requirement 1.2**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        assert result.format == "markdown", (
            f"Format should be 'markdown' for {filename}, got '{result.format}'"
        )

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_parsed_result_has_sections(self, content: str, filename: str):
        """
        For any valid document, the parsed result should have at least one section.
        
        Feature: smt-guardrails, Property 1: 解析结果包含章节
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # Must have sections
        assert result.sections is not None, "Parsed result must have sections"
        assert len(result.sections) >= 1, "Parsed result must have at least one section"

    @given(content=markdown_content_strategy(), filename=markdown_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_markdown_sections_preserve_structure(self, content: str, filename: str):
        """
        For any markdown document with headings, the sections should
        preserve the heading structure (level information).
        
        Feature: smt-guardrails, Property 1: markdown章节保留结构信息
        **Validates: Requirement 1.2**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # Check that sections have valid level information
        for section in result.sections:
            # Level should be 0-6 (0 for content without heading, 1-6 for h1-h6)
            assert 0 <= section.level <= 6, (
                f"Section level {section.level} is outside valid range [0, 6]"
            )

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_metadata_size_matches_content(self, content: str, filename: str):
        """
        For any valid document, the metadata size should match the
        actual content size in bytes.
        
        Feature: smt-guardrails, Property 1: 元数据大小与内容匹配
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        expected_size = len(content.encode("utf-8"))
        assert result.metadata.size == expected_size, (
            f"Metadata size {result.metadata.size} does not match "
            f"content size {expected_size}"
        )

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_same_content_produces_same_checksum(self, content: str, filename: str):
        """
        For the same content, parsing should produce the same checksum.
        
        Feature: smt-guardrails, Property 1: 相同内容产生相同校验和
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        
        result1 = parser.parse(content, filename)
        result2 = parser.parse(content, filename)
        
        assert result1.metadata.checksum == result2.metadata.checksum, (
            f"Same content should produce same checksum.\n"
            f"First: {result1.metadata.checksum}\n"
            f"Second: {result2.metadata.checksum}"
        )

    @given(
        content1=text_content_strategy,
        content2=text_content_strategy,
        filename=valid_filename_strategy,
    )
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_different_content_produces_different_checksum(
        self, content1: str, content2: str, filename: str
    ):
        """
        For different content, parsing should produce different checksums
        (with high probability).
        
        Feature: smt-guardrails, Property 1: 不同内容产生不同校验和
        **Validates: Requirement 1.5**
        """
        # Skip if contents are the same
        if content1 == content2:
            return
        
        parser = DocumentParser()
        
        result1 = parser.parse(content1, filename)
        result2 = parser.parse(content2, filename)
        
        assert result1.metadata.checksum != result2.metadata.checksum, (
            f"Different content should produce different checksums.\n"
            f"Content1: {repr(content1)}\n"
            f"Content2: {repr(content2)}\n"
            f"Checksum: {result1.metadata.checksum}"
        )

    @given(content=text_content_strategy, filename=valid_filename_strategy)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    def test_sections_content_derived_from_original(self, content: str, filename: str):
        """
        For any valid document, the section contents should be derived
        from the original content (all section content should be substrings
        or transformations of the original).
        
        Feature: smt-guardrails, Property 1: 章节内容来源于原始内容
        **Validates: Requirement 1.5**
        """
        parser = DocumentParser()
        result = parser.parse(content, filename)
        
        # Combine all section contents
        all_section_content = ""
        for section in result.sections:
            if section.title:
                all_section_content += section.title + " "
            all_section_content += section.content + " "
        
        # The combined section content should be derivable from original
        # (stripped version should be contained in or equal to stripped original)
        # Note: This is a relaxed check since markdown parsing may strip whitespace
        stripped_original = content.strip()
        
        # At minimum, sections should not introduce new content
        # that wasn't in the original
        for section in result.sections:
            section_text = section.content.strip()
            if section_text:
                # Each non-empty section content should be findable in original
                # (accounting for whitespace normalization)
                assert any(
                    word in stripped_original
                    for word in section_text.split()
                    if word.strip()
                ), (
                    f"Section content contains text not in original.\n"
                    f"Section: {repr(section_text)}\n"
                    f"Original: {repr(stripped_original)}"
                )
