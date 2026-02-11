"""
Unit tests for DocumentParser edge cases.

This module contains unit tests for edge cases and error conditions
in the DocumentParser class.

**Validates: Requirements 1.3, 1.4**
"""

import pytest

from src.core.document_parser import DocumentParser, DocumentParseError


class TestEmptyDocumentContent:
    """
    Tests for empty document content handling.
    
    **Validates: Requirement 1.4**
    WHEN 文档内容为空 THEN Document_Parser SHALL 返回错误信息提示文档内容不能为空
    """

    def test_empty_string_raises_error(self):
        """
        Empty string content should raise DocumentParseError.
        
        **Validates: Requirement 1.4**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("", "test.txt")
        
        assert exc_info.value.error_code == "DOC_EMPTY_CONTENT"
        assert "empty" in exc_info.value.message.lower()

    def test_none_content_raises_error(self):
        """
        None content should raise DocumentParseError.
        
        **Validates: Requirement 1.4**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse(None, "test.txt")
        
        assert exc_info.value.error_code == "DOC_EMPTY_CONTENT"

    def test_whitespace_only_content_raises_error(self):
        """
        Whitespace-only content should raise DocumentParseError.
        
        **Validates: Requirement 1.4**
        """
        parser = DocumentParser()
        
        # Test various whitespace-only strings
        whitespace_contents = [
            " ",
            "   ",
            "\t",
            "\n",
            "\r\n",
            "  \t  \n  ",
            "\n\n\n",
            "\t\t\t",
        ]
        
        for content in whitespace_contents:
            with pytest.raises(DocumentParseError) as exc_info:
                parser.parse(content, "test.txt")
            
            assert exc_info.value.error_code == "DOC_EMPTY_CONTENT", (
                f"Expected DOC_EMPTY_CONTENT for whitespace content: {repr(content)}"
            )

    def test_empty_markdown_raises_error(self):
        """
        Empty markdown content should raise DocumentParseError.
        
        **Validates: Requirement 1.4**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("", "test.md")
        
        assert exc_info.value.error_code == "DOC_EMPTY_CONTENT"


class TestUnsupportedFileFormats:
    """
    Tests for unsupported file format handling.
    
    **Validates: Requirement 1.3**
    WHEN 用户上传不支持的文件格式 THEN Document_Parser SHALL 返回明确的错误信息说明支持的格式
    """

    def test_pdf_format_raises_error(self):
        """
        PDF format should raise DocumentParseError with supported formats listed.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("Some content", "document.pdf")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"
        # Error message should list supported formats
        assert "txt" in exc_info.value.message.lower()
        assert "md" in exc_info.value.message.lower() or "markdown" in exc_info.value.message.lower()

    def test_docx_format_raises_error(self):
        """
        DOCX format should raise DocumentParseError with supported formats listed.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("Some content", "document.docx")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"
        assert "supported" in exc_info.value.message.lower()

    def test_html_format_raises_error(self):
        """
        HTML format should raise DocumentParseError with supported formats listed.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("<html><body>Content</body></html>", "page.html")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"

    def test_json_format_raises_error(self):
        """
        JSON format should raise DocumentParseError.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse('{"key": "value"}', "data.json")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"

    def test_xml_format_raises_error(self):
        """
        XML format should raise DocumentParseError.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("<root><item>value</item></root>", "data.xml")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"

    def test_no_extension_raises_error(self):
        """
        Filename without extension should raise DocumentParseError.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("Some content", "filename_without_extension")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"

    def test_empty_filename_raises_error(self):
        """
        Empty filename should raise DocumentParseError.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("Some content", "")
        
        assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT"

    def test_unknown_extension_raises_error(self):
        """
        Unknown file extension should raise DocumentParseError.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        
        unknown_extensions = [".xyz", ".abc", ".doc", ".rtf", ".csv", ".yml"]
        
        for ext in unknown_extensions:
            with pytest.raises(DocumentParseError) as exc_info:
                parser.parse("Some content", f"file{ext}")
            
            assert exc_info.value.error_code == "DOC_UNSUPPORTED_FORMAT", (
                f"Expected DOC_UNSUPPORTED_FORMAT for extension: {ext}"
            )

    def test_error_message_lists_supported_formats(self):
        """
        Error message for unsupported format should list all supported formats.
        
        **Validates: Requirement 1.3**
        """
        parser = DocumentParser()
        supported_formats = parser.get_supported_formats()
        
        with pytest.raises(DocumentParseError) as exc_info:
            parser.parse("Some content", "document.pdf")
        
        error_message = exc_info.value.message.lower()
        
        # At least some supported formats should be mentioned
        formats_mentioned = sum(
            1 for fmt in supported_formats if fmt in error_message
        )
        assert formats_mentioned > 0, (
            f"Error message should list supported formats. "
            f"Message: {exc_info.value.message}"
        )


class TestValidateFormatMethod:
    """
    Tests for the validate_format method.
    
    **Validates: Requirement 1.3**
    """

    def test_validate_txt_format(self):
        """TXT format should be valid."""
        parser = DocumentParser()
        assert parser.validate_format("test.txt") is True

    def test_validate_md_format(self):
        """MD format should be valid."""
        parser = DocumentParser()
        assert parser.validate_format("test.md") is True

    def test_validate_markdown_format(self):
        """MARKDOWN format should be valid."""
        parser = DocumentParser()
        assert parser.validate_format("test.markdown") is True

    def test_validate_uppercase_extension(self):
        """Uppercase extensions should be valid (case-insensitive)."""
        parser = DocumentParser()
        assert parser.validate_format("test.TXT") is True
        assert parser.validate_format("test.MD") is True
        assert parser.validate_format("test.MARKDOWN") is True

    def test_validate_mixed_case_extension(self):
        """Mixed case extensions should be valid."""
        parser = DocumentParser()
        assert parser.validate_format("test.Txt") is True
        assert parser.validate_format("test.Md") is True

    def test_validate_unsupported_format(self):
        """Unsupported formats should return False."""
        parser = DocumentParser()
        assert parser.validate_format("test.pdf") is False
        assert parser.validate_format("test.docx") is False
        assert parser.validate_format("test.html") is False

    def test_validate_empty_filename(self):
        """Empty filename should return False."""
        parser = DocumentParser()
        assert parser.validate_format("") is False

    def test_validate_no_extension(self):
        """Filename without extension should return False."""
        parser = DocumentParser()
        assert parser.validate_format("filename") is False


class TestGetSupportedFormats:
    """
    Tests for the get_supported_formats method.
    
    **Validates: Requirement 1.3**
    """

    def test_returns_list(self):
        """get_supported_formats should return a list."""
        parser = DocumentParser()
        formats = parser.get_supported_formats()
        assert isinstance(formats, list)

    def test_contains_txt(self):
        """Supported formats should include txt."""
        parser = DocumentParser()
        formats = parser.get_supported_formats()
        assert "txt" in formats

    def test_contains_markdown_formats(self):
        """Supported formats should include md and/or markdown."""
        parser = DocumentParser()
        formats = parser.get_supported_formats()
        assert "md" in formats or "markdown" in formats

    def test_returns_copy(self):
        """get_supported_formats should return a copy, not the original list."""
        parser = DocumentParser()
        formats1 = parser.get_supported_formats()
        formats2 = parser.get_supported_formats()
        
        # Modifying one should not affect the other
        formats1.append("test")
        assert "test" not in formats2


class TestEdgeCasesInFilenames:
    """
    Tests for edge cases in filename handling.
    """

    def test_filename_with_multiple_dots(self):
        """Filename with multiple dots should use last extension."""
        parser = DocumentParser()
        
        # Should work - last extension is .txt
        result = parser.parse("Content", "file.name.with.dots.txt")
        assert result.format == "txt"

    def test_filename_with_path_separators(self):
        """Filename with path separators should still work."""
        parser = DocumentParser()
        
        result = parser.parse("Content", "path/to/file.txt")
        assert result.format == "txt"
        assert result.filename == "path/to/file.txt"

    def test_filename_starting_with_dot(self):
        """Hidden files (starting with dot) should work if extension is valid."""
        parser = DocumentParser()
        
        result = parser.parse("Content", ".hidden.txt")
        assert result.format == "txt"

    def test_only_extension_filename(self):
        """Filename that is only an extension should be handled."""
        parser = DocumentParser()
        
        # ".txt" has no name part before the extension
        # This should still work as the extension is valid
        result = parser.parse("Content", ".txt")
        assert result.format == "txt"
