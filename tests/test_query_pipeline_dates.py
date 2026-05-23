from rag_app.pipelines.query_pipeline import QueryPipeline
from rag_app.domain.models import IndexChunk, RetrievedChunk


class DummyVectorStore:
    def search(self, query_vector, top_k):
        return []

    def iter_chunks(self):
        return []


class DummyEmbedder:
    def embed(self, text: str):
        return [0.1]


class DummyLLM:
    def generate(self, query: str, context: str) -> str:
        return "ok"


def test_extract_query_date_invalid_date_returns_none() -> None:
    pipeline = QueryPipeline(vector_store=DummyVectorStore(), embedder=DummyEmbedder(), llm=DummyLLM())
    assert pipeline._extract_query_date("2026-02-31 的天气如何？") is None


def test_extract_event_date_invalid_date_returns_none() -> None:
    pipeline = QueryPipeline(vector_store=DummyVectorStore(), embedder=DummyEmbedder(), llm=DummyLLM())
    assert pipeline._extract_event_date("事件发生于2026年2月31日") is None


def test_temporal_filter_today_prefers_relative_fact_without_explicit_date() -> None:
    pipeline = QueryPipeline(vector_store=DummyVectorStore(), embedder=DummyEmbedder(), llm=DummyLLM())

    chunk_today = RetrievedChunk(
        chunk=IndexChunk(
            chunk_id="c1",
            doc_id="d1",
            section_id="s1",
            chunk_index=0,
            text="今天降水量为250mm",
            token_count=6,
            checksum="x1",
            page_range=(1, 1),
            section_path="facts",
            source_spans=["line:1-1"],
        ),
        score=0.9,
    )
    chunk_old = RetrievedChunk(
        chunk=IndexChunk(
            chunk_id="c2",
            doc_id="d1",
            section_id="s1",
            chunk_index=1,
            text="今天是2025-3-23,降水量为300mm",
            token_count=8,
            checksum="x2",
            page_range=(1, 1),
            section_path="facts",
            source_spans=["line:2-2"],
        ),
        score=0.8,
    )

    filtered = pipeline._apply_temporal_filter("今天降水量是多少", [chunk_today, chunk_old])
    assert [item.chunk.chunk_id for item in filtered] == ["c1"]
