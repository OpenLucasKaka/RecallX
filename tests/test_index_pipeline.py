from rag_app.pipelines.index_pipeline import IndexPipeline
from rag_app.infra.vector_store import InMemoryVectorStore


class DummyEmbedder:
    def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


def test_index_pipeline_reports_content_type_and_warnings() -> None:
    pipeline = IndexPipeline(
        vector_store=InMemoryVectorStore(),
        embedder=DummyEmbedder(),
        chunk_size=50,
        chunk_overlap=10,
    )

    result = pipeline.index_text(source_name="note.md", content="# Hello\nBody text")
    report = result["report"]

    assert report["raw_content_type"] == "markdown"
    assert report["chunk_count"] >= 1
    assert "parse_warnings" in report
