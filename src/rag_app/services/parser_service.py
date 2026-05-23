from __future__ import annotations

from rag_app.domain.models import ParsedDocument, RawDocument
from rag_app.services.parsers import HtmlParser, MarkdownParser, TextParser


class ParserService:
    """把原始文本转成按行的解析块。

    原因：把解析单独抽出来，后面加 PDF / Markdown / HTML 解析器时，
    不用改清洗和切分流程。
    """

    def __init__(self) -> None:
        self.parsers = {
            "text": TextParser(),
            "markdown": MarkdownParser(),
            "html": HtmlParser(),
        }

    def parse(self, raw: RawDocument) -> ParsedDocument:
        """把一份原始文档解析成带行号的结构化文本块。

        原因：后续清洗和来源回溯都需要稳定的块边界和位置坐标。
        """
        parser = self.parsers.get(raw.content_type, self.parsers["text"])
        return parser.parse(raw)
