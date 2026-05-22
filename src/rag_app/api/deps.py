import re
from typing import Optional

from rag_app.core.config import settings
from rag_app.infra.embedding_client import EmbeddingClient
from rag_app.infra.llm_client import LLMClient
from rag_app.infra.vector_store import InMemoryVectorStore, QdrantVectorStore, VectorStore
from rag_app.pipelines.index_pipeline import IndexPipeline
from rag_app.pipelines.query_pipeline import QueryPipeline


def _safe_name(text: str) -> str:
    """把模型或服务提供方文本转换成适合集合名称的后缀。

    原因：embedding 模型名里常有 `/`、`.` 等字符，需要规范化以避免后端命名问题。
    """
    return re.sub(r"[^a-zA-Z0-9_]+", "_", text).strip("_").lower() or "default"


def _resolved_collection_name() -> str:
    """构造按向量服务提供方和模型隔离的集合名称。

    原因：不同 embedding 模型可能有不同维度，隔离 collection 可以避免维度冲突和索引混用。
    """
    base = _safe_name(settings.qdrant_collection)
    provider = _safe_name(settings.embedding_provider)
    model = _safe_name(settings.embedding_model)
    return f"{base}__{provider}__{model}"


def _build_vector_store() -> VectorStore:
    """根据运行时配置创建向量存储实例。

    原因：把服务提供方选择集中到一个工厂里，避免分散的分支逻辑。
    """
    if settings.vector_store_provider == "inmemory":
        return InMemoryVectorStore()

    return QdrantVectorStore(
        collection_name=_resolved_collection_name(),
        vector_size=settings.vector_size,
        url=settings.qdrant_url or None,
        path=settings.qdrant_path,
    )


vector_store: Optional[VectorStore] = None
embedder: Optional[EmbeddingClient] = None
llm: Optional[LLMClient] = None
index_pipeline: Optional[IndexPipeline] = None
query_pipeline: Optional[QueryPipeline] = None


def _ensure_initialized() -> None:
    """在当前线程里懒初始化共享运行时依赖。

    原因：测试和运行时可能与模块导入线程不同，懒初始化可以避免本地 Qdrant 的 sqlite 线程绑定问题。
    """
    global vector_store, embedder, llm, index_pipeline, query_pipeline
    if index_pipeline is not None and query_pipeline is not None:
        return

    vector_store = _build_vector_store()
    embedder = EmbeddingClient()
    llm = LLMClient()
    index_pipeline = IndexPipeline(
        vector_store=vector_store,
        embedder=embedder,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    query_pipeline = QueryPipeline(vector_store=vector_store, embedder=embedder, llm=llm)


def get_index_pipeline() -> IndexPipeline:
    """返回已初始化的索引流程实例。

    原因：调用方不应该关心共享依赖的生命周期细节。
    """
    _ensure_initialized()
    assert index_pipeline is not None
    return index_pipeline


def get_query_pipeline() -> QueryPipeline:
    """返回已初始化的查询流程实例。

    原因：在懒初始化之后，对外提供稳定的访问入口。
    """
    _ensure_initialized()
    assert query_pipeline is not None
    return query_pipeline


def close_resources() -> None:
    """在应用关闭时关闭基础设施客户端。

    原因：显式关闭可以减少本地 Qdrant sqlite/线程清理告警。
    """
    if vector_store is None:
        return None

    close_fn = getattr(vector_store, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            # 本地 Qdrant 与测试线程组合时，可能抛出 SQLite 线程关闭错误。
            # 这里保持“尽力关闭”，避免影响应用或测试正常退出。
            return None
