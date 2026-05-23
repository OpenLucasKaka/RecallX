from fastapi.testclient import TestClient

from rag_app.domain.models import AnswerResult
from rag_app.main import app


def test_answer_stream_rejects_empty_query() -> None:
    client = TestClient(app)

    response = client.post("/v1/answer:stream", json={"query": "", "top_k": 5})

    assert response.status_code == 400
    assert response.json()["detail"] == "query must not be empty"


def test_answer_stream_returns_sse_payload(monkeypatch) -> None:
    class StubQueryPipeline:
        def answer(self, query: str, top_k: int) -> AnswerResult:
            return AnswerResult(
                answer="ok",
                citations=["c1"],
                trace_id="t1",
                retrieved_chunk_ids=["c1"],
            )

    monkeypatch.setattr("rag_app.api.routes.get_query_pipeline", lambda: StubQueryPipeline())
    client = TestClient(app)

    response = client.post("/v1/answer:stream", json={"query": "RAG 是什么？", "top_k": 5})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "[DONE]" in response.text
