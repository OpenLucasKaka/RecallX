from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta

from rag_app.domain.models import AnswerResult
from rag_app.infra.embedding_client import EmbeddingClient
from rag_app.infra.llm_client import LLMClient
from rag_app.domain.models import RetrievedChunk
from rag_app.infra.vector_store import VectorStore
from rag_app.core.logging import get_logger


logger = get_logger(__name__)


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
        try:
            query_vector = self.embedder.embed(query)
            vector_top_k = max(top_k * 4, top_k)
            retrieved = self.vector_store.search(query_vector, top_k=vector_top_k)
            filtered = self._apply_temporal_filter(query=query, retrieved=retrieved)
            keyword_candidates = self._keyword_retrieve(query=query, top_k=vector_top_k)
            merged = self._merge_candidates(filtered, keyword_candidates)
            resolved = self._hybrid_rerank(query=query, retrieved=merged, top_k=top_k)
            if not resolved:
                return AnswerResult(
                    answer="我暂时没检索到足够证据。请补充信息边界：时间范围、数据来源或对象范围。",
                    citations=[],
                    trace_id=str(uuid.uuid4()),
                    retrieved_chunk_ids=[],
                )
            context = "\n\n".join(f"[{item.chunk.chunk_id}] {item.chunk.text}" for item in resolved)
            answer = self.llm.generate(query=query, context=context)
        except Exception:
            logger.exception("query pipeline failed", extra={"query": query, "top_k": top_k})
            raise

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

        # 对“今天”类查询优先保留“相对时间但无显式旧日期”的证据块。
        if "今天" in query or "today" in query.lower():
            relative_today_chunks: list[RetrievedChunk] = []
            for item in retrieved:
                text = item.chunk.text.lower()
                has_today = ("今天" in item.chunk.text) or ("today" in text)
                has_explicit_date = self._extract_event_date(item.chunk.text) is not None
                if has_today and not has_explicit_date:
                    relative_today_chunks.append(item)
            if relative_today_chunks:
                return relative_today_chunks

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
        # 若时间过滤后为空，回退原始召回，避免误杀导致空证据。
        logger.warning("temporal filter dropped all chunks, fallback to retrieved")
        return retrieved

    def _hybrid_rerank(self, query: str, retrieved: list[RetrievedChunk], top_k: int) -> list[RetrievedChunk]:
        """基于向量分数+关键词重叠的轻量混合重排。

        原因：不引入额外索引系统前，用低成本混合分数降低纯向量召回偏差。
        """
        if not retrieved:
            return []

        query_terms = self._tokenize_for_lexical(query)
        scored: list[tuple[RetrievedChunk, float]] = []
        for item in retrieved:
            text_terms = self._tokenize_for_lexical(item.chunk.text)
            overlap = len(query_terms & text_terms)
            lexical_score = overlap / max(len(query_terms), 1)
            hybrid_score = item.score * 0.4 + lexical_score * 0.6
            scored.append((item, hybrid_score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return [item for item, _ in scored[:top_k]]

    def _keyword_retrieve(self, query: str, top_k: int) -> list[RetrievedChunk]:
        """基于关键词重叠做补召回。

        原因：仅向量召回可能漏掉关键字强匹配的短事实，需要提供独立补召回通道。
        """
        query_terms = self._tokenize_for_lexical(query)
        if not query_terms:
            return []

        scored: list[RetrievedChunk] = []
        for chunk in self.vector_store.iter_chunks():
            text_terms = self._tokenize_for_lexical(chunk.text)
            overlap = len(query_terms & text_terms)
            if overlap == 0:
                continue
            lexical_score = overlap / max(len(query_terms), 1)
            scored.append(RetrievedChunk(chunk=chunk, score=lexical_score))

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]

    def _merge_candidates(
        self,
        vector_candidates: list[RetrievedChunk],
        keyword_candidates: list[RetrievedChunk],
    ) -> list[RetrievedChunk]:
        """按 chunk_id 去重融合向量候选与关键词候选。"""
        merged: dict[str, RetrievedChunk] = {}
        for item in vector_candidates:
            merged[item.chunk.chunk_id] = item
        for item in keyword_candidates:
            existing = merged.get(item.chunk.chunk_id)
            if existing is None or item.score > existing.score:
                merged[item.chunk.chunk_id] = item
        return list(merged.values())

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
            return self._safe_build_date(int(m_cn.group(1)), int(m_cn.group(2)), int(m_cn.group(3)))

        m_iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", query)
        if m_iso:
            return self._safe_build_date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        return None

    def _extract_event_date(self, text: str) -> date | None:
        """从分块文本中提取事件日期。

        原因：冲突消解和时间过滤都依赖文档级的时间锚点。
        """
        m_cn = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
        if m_cn:
            return self._safe_build_date(int(m_cn.group(1)), int(m_cn.group(2)), int(m_cn.group(3)))
        m_iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
        if m_iso:
            return self._safe_build_date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        return None

    def _safe_build_date(self, year: int, month: int, day: int) -> date | None:
        """安全构造日期，非法日期返回 None。

        原因：用户查询和文档文本可能包含无效日期，不能让检索链路因 ValueError 中断。
        """
        try:
            return date(year, month, day)
        except ValueError:
            logger.warning(
                "invalid date ignored in query pipeline",
                extra={"year": year, "month": month, "day": day},
            )
            return None

    def _tokenize_for_lexical(self, text: str) -> set[str]:
        """为混合排序生成轻量词法 token（中文 n-gram + 英文词）。"""
        lowered = text.lower()
        tokens: set[str] = set()
        for tok in re.findall(r"[a-z0-9]+", lowered):
            if len(tok) > 1:
                tokens.add(tok)

        han_spans = re.findall(r"[\u4e00-\u9fff]{2,}", lowered)
        for span in han_spans:
            n = len(span)
            for gram in range(2, min(4, n) + 1):
                for i in range(0, n - gram + 1):
                    tokens.add(span[i : i + gram])
        return tokens
