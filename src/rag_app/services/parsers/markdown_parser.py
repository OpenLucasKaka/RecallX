from __future__ import annotations

from markdown_it import MarkdownIt

from rag_app.domain.models import ParsedBlock, ParsedDocument, RawDocument
from rag_app.utils.text_utils import normalize_whitespace


class MarkdownParser:
    parser_name = "markdown"

    def __init__(self) -> None:
        self.md = MarkdownIt("commonmark")

    def parse(self, raw: RawDocument) -> ParsedDocument:
        tokens = self.md.parse(raw.raw_text)
        blocks: list[ParsedBlock] = []
        line_no = 1
        title = raw.source_name
        for token in tokens:
            if token.type == "heading_open":
                level = int(token.tag[1]) if token.tag.startswith("h") else 1
                continue
            if token.type == "inline" and token.map:
                content = normalize_whitespace(token.content)
                if not content:
                    continue
                prev = tokens[tokens.index(token) - 1]
                block_type = "title" if prev.type == "heading_open" else "paragraph"
                heading_level = int(prev.tag[1]) if block_type == "title" and prev.tag.startswith("h") else 0
                if block_type == "title" and title == raw.source_name:
                    title = content
                blocks.append(
                    ParsedBlock(
                        page_no=1,
                        block_type=block_type,
                        text=content,
                        heading_level=heading_level,
                        line_no_start=token.map[0] + 1,
                        line_no_end=token.map[1],
                    )
                )
                line_no = token.map[1]
        if not blocks:
            blocks.append(ParsedBlock(page_no=1, block_type="paragraph", text=normalize_whitespace(raw.raw_text), line_no_start=1, line_no_end=line_no))
        return ParsedDocument(
            source_id=raw.source_id,
            doc_type="markdown",
            title=title,
            language="unknown",
            page_items=blocks,
            parse_status="success",
            parser_name=self.parser_name,
        )
