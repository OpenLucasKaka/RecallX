from __future__ import annotations

import uuid

from rag_app.domain.models import CleanedDocument, Section, StructuredDocument


class StructureService:
    """根据清洗后的文本块构建章节层级。

    原因：章节上下文能提升检索展示效果，也方便后续做元数据过滤。
    """

    def structure(self, cleaned: CleanedDocument) -> StructuredDocument:
        """根据标题块构建最小多章节文档树。

        原因：第一阶段先把“单章节”提升到“按标题切 section”，为后续更复杂结构升级打基础。
        """
        doc_id = str(uuid.uuid4())
        sections: list[Section] = []
        outline: list[str] = []
        current_section: Section | None = None

        for block in cleaned.cleaned_blocks:
            if block.block_type == "title":
                section_id = f"{doc_id}-s{len(sections) + 1}"
                current_section = Section(
                    section_id=section_id,
                    parent_section_id=None,
                    section_path=block.text,
                    heading_level=1,
                    heading_text=block.text,
                    content_blocks=[],
                    content_block_ids=[],
                    block_types=[],
                    source_spans=[],
                )
                sections.append(current_section)
                outline.append(block.text)
                continue

            if current_section is None:
                section_id = f"{doc_id}-s{len(sections) + 1}"
                current_section = Section(
                    section_id=section_id,
                    parent_section_id=None,
                    section_path=cleaned.title,
                    heading_level=1,
                    heading_text=cleaned.title,
                    content_blocks=[],
                    content_block_ids=[],
                    block_types=[],
                    source_spans=[],
                )
                sections.append(current_section)
                if not outline:
                    outline.append(cleaned.title)

            current_section.content_blocks.append(block)
            current_section.content_block_ids.append(block.block_id)
            current_section.block_types.append(block.block_type)
            current_section.source_spans.append(f"line:{block.line_no_start}-{block.line_no_end}")
            current_section.page_range = (
                min(current_section.page_range[0], block.page_no),
                max(current_section.page_range[1], block.page_no),
            )

        return StructuredDocument(
            doc_id=doc_id,
            source_id=cleaned.source_id,
            title=cleaned.title,
            sections=sections,
            outline=outline or [cleaned.title],
            doc_metadata={"version": "v0"},
            body_items=cleaned.cleaned_blocks,
        )
