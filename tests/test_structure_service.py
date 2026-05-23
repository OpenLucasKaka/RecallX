from rag_app.domain.models import CleanedBlock, CleanedDocument
from rag_app.services.structure_service import StructureService


def test_structure_service_builds_multiple_sections_from_titles() -> None:
    cleaned = CleanedDocument(
        source_id="s1",
        title="Doc",
        cleaned_blocks=[
            CleanedBlock(block_id="b1", block_type="title", text="Doc", page_no=1, line_no_start=1, line_no_end=1),
            CleanedBlock(block_id="b2", block_type="title", text="A", page_no=1, line_no_start=2, line_no_end=2, section_hint="h1"),
            CleanedBlock(block_id="b3", block_type="paragraph", text="Body", page_no=1, line_no_start=3, line_no_end=3, section_hint="h1"),
            CleanedBlock(block_id="b4", block_type="title", text="B", page_no=1, line_no_start=4, line_no_end=4, section_hint="h1"),
        ],
        cleaning_rules=["test"],
        cleaning_log={"kept_blocks": 4, "dropped_blocks": 0},
    )

    structured = StructureService().structure(cleaned)

    assert len(structured.sections) >= 2
    assert structured.outline[0] == "Doc"
