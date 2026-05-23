from rag_app.pipelines.query_pipeline import QueryPipeline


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


def test_safe_build_date_invalid_date_returns_none_and_logs_warning(caplog) -> None:
    pipeline = QueryPipeline(vector_store=DummyVectorStore(), embedder=DummyEmbedder(), llm=DummyLLM())

    with caplog.at_level("WARNING"):
        assert pipeline._safe_build_date(2026, 2, 31) is None

    assert any("invalid date ignored" in record.message for record in caplog.records)
