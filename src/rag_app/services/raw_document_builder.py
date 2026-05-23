from __future__ import annotations

import os
import uuid
from datetime import datetime

from rag_app.domain.models import RawDocument
from rag_app.utils.hash_utils import sha256_text


class RawDocumentBuilder:
    """统一构造进入索引链路的原始文档对象。"""

    def from_text(
        self,
        title: str,
        content: str,
        source_type: str = "text",
        source_uri: str = "inline",
        mime_type: str | None = None,
    ) -> RawDocument:
        file_ext = os.path.splitext(title)[1].lower()
        content_type, resolved_mime = self._resolve_types(title=title, content=content, mime_type=mime_type, file_ext=file_ext)
        now = datetime.now()
        return RawDocument(
            source_id=str(uuid.uuid4()),
            source_type=source_type,
            source_uri=source_uri,
            source_name=title,
            file_ext=file_ext,
            content_type=content_type,
            mime_type=resolved_mime,
            checksum=sha256_text(content),
            size_bytes=len(content.encode("utf-8")),
            last_modified=None,
            ingested_at=now,
            raw_text=content,
            metadata={"source_kind": source_type},
        )

    def _resolve_types(self, title: str, content: str, mime_type: str | None, file_ext: str) -> tuple[str, str]:
        if mime_type:
            if mime_type == "text/html":
                return "html", mime_type
            if mime_type == "text/markdown":
                return "markdown", mime_type
            return "text", mime_type

        lowered = content.lower()
        if file_ext in {".md", ".markdown"}:
            return "markdown", "text/markdown"
        if file_ext == ".html" or "<html" in lowered or "<body" in lowered or "<p>" in lowered:
            return "html", "text/html"
        if file_ext == ".pdf":
            return "pdf", "application/pdf"
        return "text", "text/plain"
