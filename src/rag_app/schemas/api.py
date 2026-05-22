from pydantic import BaseModel, Field


class IngestRequest(BaseModel):
    file_path: str = Field(..., description="Local file path")


class IngestResponse(BaseModel):
    chunk_count: int
    chunk_ids: list[str]


class IngestTextRequest(BaseModel):
    title: str
    content: str


class IngestUrlRequest(BaseModel):
    url: str


class IngestReportResponse(BaseModel):
    chunk_count: int
    chunk_ids: list[str]
    report: dict


class AnswerRequest(BaseModel):
    query: str
    top_k: int = 5


class AnswerResponse(BaseModel):
    answer: str
    citations: list[str]
    trace_id: str
