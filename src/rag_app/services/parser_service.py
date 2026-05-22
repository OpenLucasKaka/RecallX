from __future__ import annotations

from rag_app.domain.models import ParsedBlock, ParsedDocument, RawDocument
from rag_app.utils.text_utils import normalize_whitespace


class ParserService:
    """把原始文本转成按行的解析块。

    原因：把解析单独抽出来，后面加 PDF / Markdown / HTML 解析器时，
    不用改清洗和切分流程。
    """

    def parse(self, raw: RawDocument) -> ParsedDocument:
        """把一份原始文档解析成带行号的结构化文本块。

        原因：后续清洗和来源回溯都需要稳定的块边界和位置坐标。
        """
        lines = [normalize_whitespace(line) for line in raw.raw_text.splitlines()]
        blocks: list[ParsedBlock] = []

        for idx, line in enumerate(lines, start=1):
            if not line:
                continue
            block_type = "title" if line.startswith("#") else "paragraph"
            blocks.append(
                ParsedBlock(
                    page_no=1,
                    block_type=block_type,
                    text=line,
                    line_no_start=idx,
                    line_no_end=idx,
                )
            )

        title = raw.file_name
        for block in blocks:
            if block.block_type == "title":
                title = block.text.lstrip("# ").strip()
                break

        return ParsedDocument(
            source_id=raw.source_id,
            doc_type=raw.file_ext.lstrip(".") or "txt",
            title=title,
            language="unknown",
            page_items=blocks,
            parse_status="success",
        )
