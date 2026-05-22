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
