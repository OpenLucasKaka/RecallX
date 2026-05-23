from __future__ import annotations

import unicodedata

from ftfy import fix_text

from rag_app.domain.models import CleanedBlock, CleanedDocument, ParsedDocument
from rag_app.utils.text_utils import normalize_whitespace


class CleanerService:
    """做确定性的文本清洗，同时保留结构元数据。

    原因：去掉噪声能提升检索质量，但仍要保留页码和行号方便追溯。
    """

    def clean(self, parsed: ParsedDocument) -> CleanedDocument:
        """清洗解析后的文本块，并记录规则使用情况。

        原因：显式日志可以让索引过程更可解释、可复现。
        """
        cleaned_blocks: list[CleanedBlock] = []
        dropped = 0
        warnings: list[str] = []

        for idx, block in enumerate(parsed.page_items, start=1):
            text = fix_text(block.text)
            text = unicodedata.normalize("NFKC", text)
            text = normalize_whitespace(text)
            if len(text) < 2:
                dropped += 1
                continue

            cleaned_blocks.append(
                CleanedBlock(
                    block_id=f"{parsed.source_id}-b{idx}",
                    block_type=block.block_type,
                    text=text,
                    page_no=block.page_no,
                    line_no_start=block.line_no_start,
                    line_no_end=block.line_no_end,
                    section_hint=f"h{block.heading_level}" if block.heading_level else "",
                    metadata=dict(block.metadata),
                )
            )

        return CleanedDocument(
            source_id=parsed.source_id,
            title=parsed.title,
            cleaned_blocks=cleaned_blocks,
            cleaning_rules=["encoding_fix", "unicode_normalize", "normalize_whitespace", "drop_too_short_lines"],
            cleaning_log={"dropped_blocks": dropped, "kept_blocks": len(cleaned_blocks)},
            warnings=warnings,
        )
