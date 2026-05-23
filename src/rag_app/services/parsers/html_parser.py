from __future__ import annotations

import trafilatura

from rag_app.domain.models import ParsedBlock, ParsedDocument, RawDocument
from rag_app.utils.text_utils import normalize_whitespace


class HtmlParser:
    parser_name = "html"

    def parse(self, raw: RawDocument) -> ParsedDocument:
        extracted = trafilatura.extract(raw.raw_text, include_comments=False, include_tables=True) or ""
        text = normalize_whitespace(extracted) or normalize_whitespace(raw.raw_text)
        warnings: list[str] = []
        if not extracted:
            warnings.append("trafilatura_fallback_to_plaintext")

        title = raw.source_name
        blocks = [ParsedBlock(page_no=1, block_type="paragraph", text=text, line_no_start=1, line_no_end=max(1, len(raw.raw_text.splitlines())))]
        return ParsedDocument(
            source_id=raw.source_id,
            doc_type="html",
            title=title,
            language="unknown",
            page_items=blocks,
            parse_status="success",
            parser_name=self.parser_name,
            warnings=warnings,
        )
