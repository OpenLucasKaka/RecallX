from datetime import datetime

from rag_app.services.raw_document_builder import RawDocumentBuilder


def test_build_raw_document_from_text_sets_content_metadata() -> None:
    builder = RawDocumentBuilder()

    raw = builder.from_text(title="note.md", content="# Title\nBody", source_type="inline", source_uri="inline")

    assert raw.source_name == "note.md"
    assert raw.content_type == "markdown"
    assert raw.mime_type == "text/markdown"
    assert raw.ingested_at is not None
    assert raw.last_modified is None
    assert raw.metadata["source_kind"] == "inline"


def test_build_raw_document_from_text_infers_html_when_content_looks_like_html() -> None:
    builder = RawDocumentBuilder()

    raw = builder.from_text(title="page", content="<html><body>hello</body></html>")

    assert raw.content_type == "html"
    assert raw.mime_type == "text/html"
