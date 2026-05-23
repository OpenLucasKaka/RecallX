from __future__ import annotations

from rag_app.domain.models import ParsedBlock, ParsedDocument, RawDocument
from rag_app.utils.text_utils import normalize_whitespace


class TextParser:
    parser_name = "text"

    def parse(self, raw: RawDocument) -> ParsedDocument:
        lines = [normalize_whitespace(line) for line in raw.raw_text.splitlines()]
        blocks: list[ParsedBlock] = []
        for idx, line in enumerate(lines, start=1):
            if not line:
                continue
            block_type = "title" if line.startswith("#") else "paragraph"
            heading_level = 1 if block_type == "title" else 0
            blocks.append(
                ParsedBlock(
                    page_no=1,
                    block_type=block_type,
                    text=line.lstrip("# ").strip() if block_type == "title" else line,
                    heading_level=heading_level,
                    line_no_start=idx,
                    line_no_end=idx,
                )
            )

        title = raw.source_name
        for block in blocks:
            if block.block_type == "title":
                title = block.text
                break

        return ParsedDocument(
            source_id=raw.source_id,
            doc_type=raw.content_type,
            title=title,
            language="unknown",
            page_items=blocks,
            parse_status="success",
            parser_name=self.parser_name,
        )
