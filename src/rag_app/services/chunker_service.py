from __future__ import annotations

import logging

from rag_app.core.config import settings
from rag_app.domain.models import IndexChunk, StructuredDocument
from rag_app.utils.hash_utils import sha256_text
from rag_app.utils.text_utils import estimate_token_count

logger = logging.getLogger(__name__)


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
        self.semantic_enabled = settings.semantic_chunking_enabled

    def chunk(self, doc: StructuredDocument) -> list[IndexChunk]:
        """生成带重叠的文本分块，并附上来源元数据。

        原因：重叠可以减少边界信息丢失，元数据可以保留原文可追溯性。
        """
        chunks: list[IndexChunk] = []
        chunk_idx = 0

        for section in doc.sections:
            for block in section.content_blocks:
                if not block.text.strip():
                    continue

                semantic_parts = self._semantic_split(block.text) if self.semantic_enabled else None
                if semantic_parts is None:
                    semantic_parts = self._window_split(block.text)

                for chunk_text in semantic_parts:
                    chunks.append(
                        self._build_chunk(
                            doc_id=doc.doc_id,
                            section_id=section.section_id,
                            section_path=section.section_path,
                            chunk_index=chunk_idx,
                            chunk_text=chunk_text,
                            line_start=block.line_no_start,
                            line_end=block.line_no_end,
                            page_no=block.page_no,
                        )
                    )
                    chunk_idx += 1

        return chunks

    def _window_split(self, text: str) -> list[str]:
        words = text.split()
        if not words:
            return []
        if len(words) <= self.chunk_size:
            return [text]

        step = max(self.chunk_size - self.chunk_overlap, 1)
        parts: list[str] = []
        i = 0
        while i < len(words):
            part = words[i : i + self.chunk_size]
            parts.append(" ".join(part))
            i += step
        return parts

    def _semantic_split(self, text: str) -> list[str] | None:
        """可选语义切分；不可用或失败时返回 None 让上层回退窗口切分。"""
        try:
            from llama_index.core.node_parser import SemanticSplitterNodeParser
            from llama_index.core.schema import Document
        except Exception:
            return None

        try:
            embed_model = _EmbeddingAdapter()
            splitter = SemanticSplitterNodeParser(
                embed_model=embed_model,
                breakpoint_percentile_threshold=settings.semantic_breakpoint_percentile,
                buffer_size=settings.semantic_buffer_size,
            )
            nodes = splitter.get_nodes_from_documents([Document(text=text)])
            parts = [n.text.strip() for n in nodes if n.text and n.text.strip()]
            if not parts:
                return None

            # 保底长度控制，避免异常切分结果过细。
            bounded: list[str] = []
            for p in parts:
                token_count = estimate_token_count(p)
                if token_count < settings.semantic_min_chunk_tokens and bounded:
                    bounded[-1] = f"{bounded[-1]} {p}".strip()
                else:
                    bounded.append(p)
            return bounded
        except Exception as exc:
            logger.warning("semantic chunking fallback to window split: %s", exc)
            return None

    def _build_chunk(
        self,
        doc_id: str,
        section_id: str,
        section_path: str,
        chunk_index: int,
        chunk_text: str,
        line_start: int,
        line_end: int,
        page_no: int,
    ) -> IndexChunk:
        token_count = estimate_token_count(chunk_text)
        chunk_id = f"{doc_id}-c{chunk_index}"
        return IndexChunk(
            chunk_id=chunk_id,
            doc_id=doc_id,
            section_id=section_id,
            chunk_index=chunk_index,
            text=chunk_text,
            token_count=token_count,
            checksum=sha256_text(chunk_text),
            page_range=(page_no, page_no),
            section_path=section_path,
            source_spans=[f"line:{line_start}-{line_end}"],
        )


class _EmbeddingAdapter:
    """适配项目 EmbeddingClient 到 LlamaIndex 语义切分所需接口。"""

    def __init__(self) -> None:
        from rag_app.infra.embedding_client import EmbeddingClient

        self.client = EmbeddingClient()

    def get_text_embedding(self, text: str) -> list[float]:
        return self.client.embed(text)
