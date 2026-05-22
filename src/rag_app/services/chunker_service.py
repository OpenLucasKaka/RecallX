from __future__ import annotations

from rag_app.domain.models import IndexChunk, StructuredDocument
from rag_app.utils.hash_utils import sha256_text
from rag_app.utils.text_utils import estimate_token_count


class ChunkerService:
    """把结构化文档切成适合检索的文本分块。

    原因：控制文本分块尺寸可以降低上下文成本，同时提升匹配质量。
    """

    def __init__(self, chunk_size: int, chunk_overlap: int) -> None:
        """保存切分参数，保证分块生成过程可重复。

        原因：把参数集中管理，便于调参和做实验对比。
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk(self, doc: StructuredDocument) -> list[IndexChunk]:
        """生成带重叠的文本分块，并附上来源元数据。

        原因：重叠可以减少边界信息丢失，元数据可以保留原文可追溯性。
        """
        chunks: list[IndexChunk] = []

        for section in doc.sections:
            full_text = "\n".join(block.text for block in section.content_blocks)
            words = full_text.split()
            if not words:
                continue

            step = max(self.chunk_size - self.chunk_overlap, 1)
            i = 0
            chunk_idx = 0
            while i < len(words):
                part = words[i : i + self.chunk_size]
                chunk_text = " ".join(part)
                token_count = estimate_token_count(chunk_text)
                chunk_id = f"{doc.doc_id}-c{chunk_idx}"
                chunks.append(
                    IndexChunk(
                        chunk_id=chunk_id,
                        doc_id=doc.doc_id,
                        section_id=section.section_id,
                        chunk_index=chunk_idx,
                        text=chunk_text,
                        token_count=token_count,
                        checksum=sha256_text(chunk_text),
                        page_range=(1, 1),
                        section_path=section.section_path,
                        source_spans=[f"line:{section.content_blocks[0].line_no_start}-end"],
                    )
                )
                i += step
                chunk_idx += 1

        return chunks
