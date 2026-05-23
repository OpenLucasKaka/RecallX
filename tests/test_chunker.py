from rag_app.domain.models import CleanedBlock, Section, StructuredDocument
from rag_app.services.chunker_service import ChunkerService


def test_chunker_generates_chunks() -> None:
    doc = StructuredDocument(
        doc_id="d1",
        source_id="s1",
        title="doc",
        sections=[
            Section(
                section_id="sec1",
                parent_section_id=None,
                section_path="doc",
                heading_level=1,
                heading_text="doc",
                content_blocks=[
                    CleanedBlock(
                        block_id="b1",
                        block_type="paragraph",
                        text="hello world " * 60,
                        page_no=1,
                        line_no_start=1,
                        line_no_end=1,
                    )
                ],
            )
        ],
        outline=["doc"],
        doc_metadata={},
    )

    chunker = ChunkerService(chunk_size=50, chunk_overlap=10)
    chunks = chunker.chunk(doc)

    assert len(chunks) >= 1
    assert all(c.text for c in chunks)


def test_chunker_keeps_short_fact_blocks_separate() -> None:
    doc = StructuredDocument(
        doc_id="d2",
        source_id="s2",
        title="facts",
        sections=[
            Section(
                section_id="sec2",
                parent_section_id=None,
                section_path="facts",
                heading_level=1,
                heading_text="facts",
                content_blocks=[
                    CleanedBlock(
                        block_id="b1",
                        block_type="paragraph",
                        text="1. 今天降水量为250mm",
                        page_no=1,
                        line_no_start=1,
                        line_no_end=1,
                    ),
                    CleanedBlock(
                        block_id="b2",
                        block_type="paragraph",
                        text="2. 今天是2025-3-23,降水量为300mm",
                        page_no=1,
                        line_no_start=2,
                        line_no_end=2,
                    ),
                ],
            )
        ],
        outline=["facts"],
        doc_metadata={},
    )

    chunker = ChunkerService(chunk_size=500, chunk_overlap=80)
    chunks = chunker.chunk(doc)

    assert len(chunks) == 2
    assert chunks[0].text == "1. 今天降水量为250mm"
    assert chunks[1].text == "2. 今天是2025-3-23,降水量为300mm"


def test_chunker_semantic_enabled_falls_back_to_window_split(monkeypatch) -> None:
    monkeypatch.setattr("rag_app.services.chunker_service.settings.semantic_chunking_enabled", True)

    doc = StructuredDocument(
        doc_id="d3",
        source_id="s3",
        title="doc",
        sections=[
            Section(
                section_id="sec3",
                parent_section_id=None,
                section_path="doc",
                heading_level=1,
                heading_text="doc",
                content_blocks=[
                    CleanedBlock(
                        block_id="b1",
                        block_type="paragraph",
                        text="hello world " * 70,
                        page_no=1,
                        line_no_start=1,
                        line_no_end=1,
                    )
                ],
            )
        ],
        outline=["doc"],
        doc_metadata={},
    )

    chunker = ChunkerService(chunk_size=50, chunk_overlap=10)
    chunks = chunker.chunk(doc)

    assert len(chunks) >= 2
