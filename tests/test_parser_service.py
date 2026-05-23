from rag_app.domain.models import RawDocument
from rag_app.services.parser_service import ParserService


def test_parser_service_routes_markdown_and_preserves_heading() -> None:
    raw = RawDocument(
        source_id="s1",
        source_type="text",
        source_uri="inline",
        source_name="doc.md",
        file_ext=".md",
        content_type="markdown",
        mime_type="text/markdown",
        checksum="c1",
        size_bytes=20,
        last_modified=None,
        ingested_at=None,  # type: ignore[arg-type]
        raw_text="# Hello\nBody",
        metadata={},
    )

    parsed = ParserService().parse(raw)

    assert parsed.doc_type == "markdown"
    assert parsed.page_items[0].block_type == "title"
    assert parsed.page_items[0].heading_level == 1
    assert parsed.parser_name == "markdown"


def test_parser_service_routes_html_and_preserves_main_text() -> None:
    raw = RawDocument(
        source_id="s2",
        source_type="url",
        source_uri="https://example.com",
        source_name="page.html",
        file_ext=".html",
        content_type="html",
        mime_type="text/html",
        checksum="c2",
        size_bytes=40,
        last_modified=None,
        ingested_at=None,  # type: ignore[arg-type]
        raw_text="<html><body><h1>Title</h1><p>Body</p></body></html>",
        metadata={},
    )

    parsed = ParserService().parse(raw)

    assert parsed.doc_type == "html"
    assert parsed.page_items
    assert parsed.parser_name == "html"
