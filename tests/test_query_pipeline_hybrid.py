from rag_app.domain.models import IndexChunk, RetrievedChunk
from rag_app.pipelines.query_pipeline import QueryPipeline


class DummyEmbedder:
    def embed(self, text: str):
        return [0.1]


class DummyLLM:
    def generate(self, query: str, context: str) -> str:
        return "ok"


class EmptyStore:
    def search(self, query_vector, top_k):
        return []

    def iter_chunks(self):
        return []


class FixedStore:
    def __init__(self, chunks):
        self._chunks = chunks

    def search(self, query_vector, top_k):
        return self._chunks[:top_k]

    def iter_chunks(self):
        return [item.chunk for item in self._chunks]


def test_answer_returns_clarification_when_no_evidence() -> None:
    pipeline = QueryPipeline(vector_store=EmptyStore(), embedder=DummyEmbedder(), llm=DummyLLM())
    result = pipeline.answer("今天降水量是多少", top_k=5)
    assert "补充信息边界" in result.answer
    assert result.citations == []


def test_hybrid_rerank_prioritizes_keyword_overlap() -> None:
    chunk_low_overlap = RetrievedChunk(
        chunk=IndexChunk(
            chunk_id="c1",
            doc_id="d1",
            section_id="s1",
            chunk_index=0,
            text="今天风速为3m/s",
            token_count=5,
            checksum="x1",
            page_range=(1, 1),
            section_path="facts",
            source_spans=["line:1-1"],
        ),
        score=0.99,
    )
    chunk_high_overlap = RetrievedChunk(
        chunk=IndexChunk(
            chunk_id="c2",
            doc_id="d1",
            section_id="s1",
            chunk_index=1,
            text="今天降水量为250mm",
            token_count=5,
            checksum="x2",
            page_range=(1, 1),
            section_path="facts",
            source_spans=["line:2-2"],
        ),
        score=0.7,
    )
    pipeline = QueryPipeline(
        vector_store=FixedStore([chunk_low_overlap, chunk_high_overlap]),
        embedder=DummyEmbedder(),
        llm=DummyLLM(),
    )
    reranked = pipeline._hybrid_rerank("今天降水量是多少", [chunk_low_overlap, chunk_high_overlap], top_k=2)
    assert reranked[0].chunk.chunk_id == "c2"


def test_hybrid_merge_includes_keyword_only_candidates() -> None:
    vector_chunk = RetrievedChunk(
        chunk=IndexChunk(
            chunk_id="c1",
            doc_id="d1",
            section_id="s1",
            chunk_index=0,
            text="今天风速为3m/s",
            token_count=5,
            checksum="x1",
            page_range=(1, 1),
            section_path="facts",
            source_spans=["line:1-1"],
        ),
        score=0.95,
    )
    keyword_chunk = RetrievedChunk(
        chunk=IndexChunk(
            chunk_id="c2",
            doc_id="d1",
            section_id="s1",
            chunk_index=1,
            text="今天降水量为250mm",
            token_count=5,
            checksum="x2",
            page_range=(1, 1),
            section_path="facts",
            source_spans=["line:2-2"],
        ),
        score=0.1,
    )

    class PartStore(FixedStore):
        def search(self, query_vector, top_k):
            return [vector_chunk]

        def iter_chunks(self):
            return [vector_chunk.chunk, keyword_chunk.chunk]

    pipeline = QueryPipeline(
        vector_store=PartStore([vector_chunk]),
        embedder=DummyEmbedder(),
        llm=DummyLLM(),
    )
    result = pipeline.answer("今天降水量是多少", top_k=1)
    assert result.citations == ["c2"]
