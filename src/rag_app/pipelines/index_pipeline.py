from __future__ import annotations

import os
from typing import Any

from rag_app.domain.models import IndexChunk, RawDocument
from rag_app.infra.embedding_client import EmbeddingClient
from rag_app.infra.vector_store import VectorStore
from rag_app.services.chunker_service import ChunkerService
from rag_app.services.cleaner_service import CleanerService
from rag_app.services.parser_service import ParserService
from rag_app.services.raw_document_builder import RawDocumentBuilder
from rag_app.services.structure_service import StructureService


class IndexPipeline:
    """面向单个数据源文件的端到端离线索引流程。

    原因：把各阶段串起来后，边界更清晰，也更方便测试。
    """

    def __init__(self, vector_store: VectorStore, embedder: EmbeddingClient, chunk_size: int, chunk_overlap: int) -> None:
        """装配索引依赖和分块策略。

        原因：通过构造注入依赖，切换后端时不用改业务逻辑。
        """
        self.vector_store = vector_store
        self.embedder = embedder
        self.parser = ParserService()
        self.cleaner = CleanerService()
        self.structurer = StructureService()
        self.chunker = ChunkerService(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        self.raw_builder = RawDocumentBuilder()

    def index_file(self, file_path: str) -> list[IndexChunk]:
        """把本地文本文件索引到向量存储中。

        原因：这是离线阶段的核心步骤，用来准备可检索的 chunk。
        """
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        result = self.index_text(
            source_name=os.path.basename(file_path),
            content=content,
            source_type="file",
            source_uri=file_path,
            file_ext=os.path.splitext(file_path)[1],
        )
        return result["chunks"]

    def index_text(
        self,
        source_name: str,
        content: str,
        source_type: str = "text",
        source_uri: str = "inline",
        file_ext: str = ".txt",
    ) -> dict[str, Any]:
        """索引原始文本，并返回分块与处理报告。

        原因：上传界面需要看到透明的处理中间结果，方便判断质量。
        """
        raw = self.raw_builder.from_text(
            title=source_name,
            content=content,
            source_type=source_type,
            source_uri=source_uri,
        )
        return self.index_raw(raw)

    def index_raw(self, raw: RawDocument) -> dict[str, Any]:
        parsed = self.parser.parse(raw)
        cleaned = self.cleaner.clean(parsed)
        structured = self.structurer.structure(cleaned)
        chunks = self.chunker.chunk(structured)

        for chunk in chunks:
            vector = self.embedder.embed(chunk.text)
            self.vector_store.upsert(chunk, vector)

        report = {
            "source_name": raw.source_name,
            "raw_size_bytes": raw.size_bytes,
            "raw_content_type": raw.content_type,
            "parsed_block_count": len(parsed.page_items),
            "cleaned_block_count": len(cleaned.cleaned_blocks),
            "dropped_blocks": cleaned.cleaning_log.get("dropped_blocks", 0),
            "parse_warnings": parsed.warnings,
            "clean_warnings": cleaned.warnings,
            "chunk_count": len(chunks),
            "parsed_preview": [b.text for b in parsed.page_items[:5]],
            "cleaned_preview": [b.text for b in cleaned.cleaned_blocks[:5]],
            "chunk_preview": [c.text[:220] for c in chunks[:5]],
            "chunk_ids": [c.chunk_id for c in chunks],
        }
        return {"chunks": chunks, "report": report}
