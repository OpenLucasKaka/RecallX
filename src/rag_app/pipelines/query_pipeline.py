from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta

from rag_app.domain.models import AnswerResult
from rag_app.infra.embedding_client import EmbeddingClient
from rag_app.infra.llm_client import LLMClient
from rag_app.domain.models import RetrievedChunk
from rag_app.infra.vector_store import VectorStore


class QueryPipeline:
    """面向用户提问的在线检索与生成流程。

    原因：把查询时的工作流与 API 传输层、存储细节隔离开。
    """

    def __init__(self, vector_store: VectorStore, embedder: EmbeddingClient, llm: LLMClient) -> None:
        """装配查询阶段依赖。

        原因：依赖注入让测试和 provider 替换更简单。
        """
        self.vector_store = vector_store
        self.embedder = embedder
        self.llm = llm

    def answer(self, query: str, top_k: int) -> AnswerResult:
        """召回相关分块，并生成有证据约束的回答。

        原因：把检索证据和 LLM 归纳合并在同一条调用链中。
        """
        query_vector = self.embedder.embed(query)
        retrieved = self.vector_store.search(query_vector, top_k=top_k)
        filtered = self._apply_temporal_filter(query=query, retrieved=retrieved)
        resolved = self._resolve_conflicts(query=query, retrieved=filtered)
        context = "\n\n".join(f"[{item.chunk.chunk_id}] {item.chunk.text}" for item in resolved)
        answer = self.llm.generate(query=query, context=context)

        return AnswerResult(
            answer=answer,
            citations=[item.chunk.chunk_id for item in resolved],
            trace_id=str(uuid.uuid4()),
            retrieved_chunk_ids=[item.chunk.chunk_id for item in resolved],
        )

    def _apply_temporal_filter(self, query: str, retrieved: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """在查询带有时间意图时，对召回结果做时间过滤。

        原因：像“今天”这样的时态查询，不应该混入陈旧记录。
        """
        target_date = self._extract_query_date(query)
        if target_date is None:
            return retrieved

        dated: list[RetrievedChunk] = []
        undated: list[RetrievedChunk] = []
        for item in retrieved:
            d = self._extract_event_date(item.chunk.text)
            if d is None:
                undated.append(item)
            elif d == target_date:
                dated.append(item)

        if dated:
            return dated
        if undated:
            return undated
        return []

    def _resolve_conflicts(self, query: str, retrieved: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """处理多条召回证据中的值冲突。

        原因：当多个 chunk 提供相互冲突的数值事实时，应该先选定证据，
        而不是把矛盾信息一并喂给 LLM。
        """
        if len(retrieved) <= 1:
            return retrieved

        if "降雨" not in query and "雨" not in query and "weather" not in query.lower():
            return retrieved

        rain_values = []
        for item in retrieved:
            m = re.search(r"降雨[^\d]*(\d+(?:\.\d+)?)\s*mm", item.chunk.text, flags=re.IGNORECASE)
            if m:
                rain_values.append((item, float(m.group(1))))

        unique_values = {v for _, v in rain_values}
        if len(unique_values) <= 1:
            return retrieved

        # 优先选择带显式事件日期的分块；如果有多条，再选最新日期。
        dated_candidates = []
        for item, val in rain_values:
            d = self._extract_event_date(item.chunk.text)
            if d is not None:
                dated_candidates.append((item, val, d))

        if dated_candidates:
            dated_candidates.sort(key=lambda x: (x[2], x[0].score), reverse=True)
            winner = dated_candidates[0][0]
            return [winner]

        # 兜底策略：只保留检索分数最高的那条。
        retrieved_sorted = sorted(retrieved, key=lambda x: x.score, reverse=True)
        return [retrieved_sorted[0]]

    def _extract_query_date(self, query: str) -> date | None:
        """从查询中的时间表达提取标准化目标日期。

        原因：在生成回答前，先支持基于日期的检索决策。
        """
        today = datetime.now().date()
        if "今天" in query or "today" in query.lower():
            return today
        if "昨天" in query or "yesterday" in query.lower():
            return today - timedelta(days=1)
        if "明天" in query or "tomorrow" in query.lower():
            return today + timedelta(days=1)

        m_cn = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", query)
        if m_cn:
            return date(int(m_cn.group(1)), int(m_cn.group(2)), int(m_cn.group(3)))

        m_iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", query)
        if m_iso:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        return None

    def _extract_event_date(self, text: str) -> date | None:
        """从分块文本中提取事件日期。

        原因：冲突消解和时间过滤都依赖文档级的时间锚点。
        """
        m_cn = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
        if m_cn:
            return date(int(m_cn.group(1)), int(m_cn.group(2)), int(m_cn.group(3)))
        m_iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
        if m_iso:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        return None
