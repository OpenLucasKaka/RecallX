from __future__ import annotations

import uuid

from rag_app.domain.models import CleanedDocument, Section, StructuredDocument


class StructureService:
    """根据清洗后的文本块构建章节层级。

    原因：章节上下文能提升检索展示效果，也方便后续做元数据过滤。
    """

    def structure(self, cleaned: CleanedDocument) -> StructuredDocument:
        """先构建一个最小的单章节文档树。

        原因：当前版本先保持流程简单，同时保留后续扩展多章节结构的入口。
        """
        doc_id = str(uuid.uuid4())
        section_id = f"{doc_id}-s1"

        section = Section(
            section_id=section_id,
            parent_section_id=None,
            section_path=cleaned.title,
            heading_level=1,
            heading_text=cleaned.title,
            content_blocks=cleaned.cleaned_blocks,
        )

        return StructuredDocument(
            doc_id=doc_id,
            source_id=cleaned.source_id,
            title=cleaned.title,
            sections=[section],
            outline=[cleaned.title],
            doc_metadata={"version": "v0"},
        )
