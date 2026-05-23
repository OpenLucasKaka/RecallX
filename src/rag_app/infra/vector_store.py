from __future__ import annotations

import uuid
from abc import ABC, abstractmethod

from qdrant_client import QdrantClient
from qdrant_client.http import models

from rag_app.domain.models import IndexChunk, RetrievedChunk
from rag_app.utils.text_utils import normalize_whitespace


class VectorStore(ABC):
    """索引与检索流程共用的向量存储抽象接口。

    原因：通过接口隔离业务流程与底层存储实现。
    """

    @abstractmethod
    def upsert(self, chunk: IndexChunk, vector: list[float]) -> None:
        """插入或更新一条文本分块向量记录。

        原因：文档重复处理时，索引过程需要保持幂等。
        """
        raise NotImplementedError

    @abstractmethod
    def search(self, query_vector: list[float], top_k: int) -> list[RetrievedChunk]:
        """返回与查询向量最相似的前 k 条文本分块。

        原因：检索流程希望拿到与后端实现无关的统一相似度搜索能力。
        """
        raise NotImplementedError

    def close(self) -> None:
        """在需要时释放后端资源。

        原因：有些后端会持有文件句柄或网络连接，需要显式关闭。
        """
        return None

    def iter_chunks(self) -> list[IndexChunk]:
        """返回当前存储中的所有 chunk 快照。

        原因：支持关键词检索/混合检索时，需要独立于向量相似度的候选集合。
        """
        return []


class InMemoryVectorStore(VectorStore):
    """用于本地快速调试的内存向量存储实现。

    原因：单元测试和冒烟验证时，不需要依赖外部服务。
    """

    def __init__(self) -> None:
        """初始化内存中的文本分块和向量映射表。

        原因：让开发环境下的实现足够简单且可预测。
        """
        self._chunks: dict[str, IndexChunk] = {}
        self._vectors: dict[str, list[float]] = {}

    def upsert(self, chunk: IndexChunk, vector: list[float]) -> None:
        """按文本分块编号保存元数据和向量。

        原因：回答阶段除了分数，还需要原始文本分块内容和元数据。
        """
        self._chunks[chunk.chunk_id] = chunk
        self._vectors[chunk.chunk_id] = vector

    def search(self, query_vector: list[float], top_k: int) -> list[RetrievedChunk]:
        """遍历所有向量计算余弦相似度，并返回前 k 条结果。

        原因：在初版的小规模本地数据场景里，暴力搜索已经足够。
        """
        scored: list[RetrievedChunk] = []
        for chunk_id, vector in self._vectors.items():
            score = _cosine_similarity(query_vector, vector)
            scored.append(RetrievedChunk(chunk=self._chunks[chunk_id], score=score))

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]

    def iter_chunks(self) -> list[IndexChunk]:
        """返回内存中所有 chunk。"""
        return list(self._chunks.values())


class QdrantVectorStore(VectorStore):
    """基于 Qdrant 的持久化向量存储实现。

    原因：支持重启后保留索引，也更接近真实检索环境。
    """

    def __init__(self, collection_name: str, vector_size: int, url: str | None = None, path: str | None = None) -> None:
        """创建 Qdrant 客户端，并确保集合已存在。

        原因：启动时先检查集合，避免运行时索引失败。
        """
        self.client = QdrantClient(url=url) if url else QdrantClient(path=path or ".qdrant")
        self.collection_name = collection_name
        self.vector_size = vector_size
        if vector_size > 0:
            self._ensure_collection(vector_size=vector_size)
        self._chunks: dict[str, IndexChunk] = {}

    def _ensure_collection(self, vector_size: int) -> None:
        """如果缺少集合，则按预期向量结构创建。

        原因：向量维度和距离类型必须一致，检索才有效。
        """
        collections = self.client.get_collections().collections
        exists = any(c.name == self.collection_name for c in collections)
        if exists:
            return

        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=models.VectorParams(size=vector_size, distance=models.Distance.COSINE),
        )

    def upsert(self, chunk: IndexChunk, vector: list[float]) -> None:
        """把向量点和分块负载写入 Qdrant。

        原因：把来源元数据和向量一起存储，方便检索后直接组装结果。
        """
        self._ensure_collection(vector_size=len(vector))
        self._chunks[chunk.chunk_id] = chunk

        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id))
        self.client.upsert(
            collection_name=self.collection_name,
            points=[
                models.PointStruct(
                    id=point_id,
                    vector=vector,
                    payload={
                        "chunk_id": chunk.chunk_id,
                        "doc_id": chunk.doc_id,
                        "section_id": chunk.section_id,
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.text,
                        "token_count": chunk.token_count,
                        "checksum": chunk.checksum,
                        "page_range_start": chunk.page_range[0],
                        "page_range_end": chunk.page_range[1],
                        "section_path": chunk.section_path,
                        "source_spans": chunk.source_spans,
                    },
                )
            ],
        )

    def search(self, query_vector: list[float], top_k: int) -> list[RetrievedChunk]:
        """查询 Qdrant，并映射回领域层的检索对象。

        原因：无论底层后端是什么，pipeline 都希望拿到统一的 `RetrievedChunk`。
        """
        results = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=top_k,
            with_payload=True,
        ).points

        retrieved: list[RetrievedChunk] = []
        for point in results:
            payload = point.payload or {}
            chunk_id = str(payload.get("chunk_id") or point.id)

            chunk = self._chunks.get(chunk_id)
            if chunk is None:
                chunk = IndexChunk(
                    chunk_id=chunk_id,
                    doc_id=str(payload.get("doc_id", "")),
                    section_id=str(payload.get("section_id", "")),
                    chunk_index=int(payload.get("chunk_index", 0)),
                    text=str(payload.get("text", "")),
                    token_count=int(payload.get("token_count", 0)),
                    checksum=str(payload.get("checksum", "")),
                    page_range=(
                        int(payload.get("page_range_start", 1)),
                        int(payload.get("page_range_end", 1)),
                    ),
                    section_path=str(payload.get("section_path", "")),
                    source_spans=list(payload.get("source_spans", [])),
                )

            retrieved.append(RetrievedChunk(chunk=chunk, score=float(point.score or 0.0)))

        return retrieved

    def close(self) -> None:
        """关闭 qdrant 客户端并释放本地持久化句柄。

        原因：显式关闭可以减少退出时的 sqlite 线程或析构告警。
        """
        self.client.close()

    def iter_chunks(self) -> list[IndexChunk]:
        """返回当前进程持有的 chunk 快照。"""
        return list(self._chunks.values())


def _cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """计算两个向量之间的余弦相似度。

    原因：在内存模式下，这是一种简单且不受尺度影响的相关性分数。
    """
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0

    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = sum(x * x for x in v1) ** 0.5
    norm2 = sum(x * x for x in v2) ** 0.5
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


def dummy_text_embedding(text: str, dims: int = 32) -> list[float]:
    """构造确定性的伪 embedding，用于本地无接口测试。

    原因：在接入真实付费 embedding 服务前，也能跑通全链路。
    """
    normalized = normalize_whitespace(text).lower()
    vector = [0.0] * dims
    for idx, ch in enumerate(normalized):
        vector[idx % dims] += (ord(ch) % 31) / 31.0
    return vector
