from rag_app.domain.models import ParsedBlock, ParsedDocument
from rag_app.services.cleaner_service import CleanerService


def test_cleaner_fixes_encoding_and_normalizes_unicode() -> None:
    parsed = ParsedDocument(
        source_id="s1",
        doc_type="text",
        title="doc",
        language="unknown",
        page_items=[
            ParsedBlock(page_no=1, block_type="paragraph", text="cafÃ©  １"),
        ],
        parse_status="success",
    )

    cleaned = CleanerService().clean(parsed)

    assert cleaned.cleaned_blocks[0].text == "café 1"
    assert "encoding_fix" in cleaned.cleaning_rules
    assert "unicode_normalize" in cleaned.cleaning_rules
