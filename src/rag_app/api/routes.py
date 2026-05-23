import asyncio
import json
from pathlib import Path

import requests
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from rag_app.api.deps import get_index_pipeline, get_query_pipeline
from rag_app.core.logging import get_logger
from rag_app.schemas.api import (
    AnswerRequest,
    AnswerResponse,
    IngestReportResponse,
    IngestRequest,
    IngestResponse,
    IngestTextRequest,
    IngestUrlRequest,
)

router = APIRouter()
logger = get_logger(__name__)


@router.get("/")
async def web_home() -> FileResponse:
    """提供内置网页工作台，用于上传和问答。

    原因：给使用者一个统一入口，完成上传、检查和提问。
    """
    web_path = Path(__file__).resolve().parents[1] / "web" / "index.html"
    return FileResponse(str(web_path))

@router.post("/v1/documents:ingest", response_model=IngestResponse)
async def ingest_document(req: IngestRequest) -> IngestResponse:
    """索引一份本地文档，并返回生成的分块编号。

    原因：显式的入库接口可以让离线索引的触发时机更可控。
    """
    try:
        index_pipeline = get_index_pipeline()
        chunks = index_pipeline.index_file(req.file_path)
    except FileNotFoundError as exc:
        logger.exception("ingest_document failed", extra={"file_path": req.file_path})
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return IngestResponse(chunk_count=len(chunks), chunk_ids=[c.chunk_id for c in chunks])


@router.post("/v1/documents:ingest_upload", response_model=IngestReportResponse)
async def ingest_upload(file: UploadFile = File(...)) -> IngestReportResponse:
    """索引上传文件内容，并返回中间处理报告。

    原因：界面用户需要立即看到数据是如何被解析和切分的。
    """
    raw = await file.read()
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        content = raw.decode("utf-8", errors="ignore")

    index_pipeline = get_index_pipeline()
    result = index_pipeline.index_text(
        source_name=file.filename or "upload.txt",
        content=content,
        source_type="upload",
        source_uri=file.filename or "upload",
        file_ext=Path(file.filename or "upload.txt").suffix or ".txt",
    )
    report = result["report"]
    return IngestReportResponse(chunk_count=report["chunk_count"], chunk_ids=report["chunk_ids"], report=report)


@router.post("/v1/documents:ingest_text", response_model=IngestReportResponse)
async def ingest_text(req: IngestTextRequest) -> IngestReportResponse:
    """索引内联文本或 HTML 内容，并返回处理质量报告。

    原因：支持不落本地文件的快速实验和调试。
    """
    index_pipeline = get_index_pipeline()
    result = index_pipeline.index_text(
        source_name=req.title,
        content=req.content,
        source_type="inline",
        source_uri="inline",
        file_ext=".html" if "<" in req.content and ">" in req.content else ".txt",
    )
    report = result["report"]
    return IngestReportResponse(chunk_count=report["chunk_count"], chunk_ids=report["chunk_ids"], report=report)


@router.post("/v1/documents:ingest_url", response_model=IngestReportResponse)
async def ingest_url(req: IngestUrlRequest) -> IngestReportResponse:
    """抓取 URL 内容并入库，同时返回处理报告。

    原因：允许用户直接在界面中导入网页内容，快速补充知识库。
    """
    try:
        resp = requests.get(req.url, timeout=30, verify=False)
        resp.raise_for_status()
    except Exception as exc:
        logger.exception("ingest_url failed", extra={"url": req.url})
        raise HTTPException(status_code=400, detail=f"fetch url failed: {exc}") from exc

    index_pipeline = get_index_pipeline()
    result = index_pipeline.index_text(
        source_name=req.url,
        content=resp.text,
        source_type="url",
        source_uri=req.url,
        file_ext=".html",
    )
    report = result["report"]
    return IngestReportResponse(chunk_count=report["chunk_count"], chunk_ids=report["chunk_ids"], report=report)


@router.post("/v1/answer", response_model=AnswerResponse)
async def answer(req: AnswerRequest) -> AnswerResponse:
    """基于检索结果回答问题，并返回引用信息。

    原因：通过返回引用编号，确保回答过程可追溯。
    """
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query must not be empty")

    try:
        query_pipeline = get_query_pipeline()
        result = query_pipeline.answer(query=req.query, top_k=req.top_k)
    except RuntimeError as exc:
        logger.exception("answer failed with runtime error", extra={"query": req.query, "top_k": req.top_k})
        raise HTTPException(status_code=503, detail=f"query service unavailable: {exc}") from exc
    except Exception as exc:
        logger.exception("answer failed", extra={"query": req.query, "top_k": req.top_k})
        raise HTTPException(status_code=500, detail=f"query failed: {exc}") from exc
    return AnswerResponse(answer=result.answer, citations=result.citations, trace_id=result.trace_id)


@router.post("/v1/answer:stream")
async def answer_stream(req: AnswerRequest) -> StreamingResponse:
    """通过 SSE 逐步流式输出回答内容。

    原因：类似逐字输出的流式返回能降低用户感知延迟。
    """
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query must not be empty")

    try:
        query_pipeline = get_query_pipeline()
        result = query_pipeline.answer(query=req.query, top_k=req.top_k)
    except RuntimeError as exc:
        logger.exception("answer_stream failed with runtime error", extra={"query": req.query, "top_k": req.top_k})
        raise HTTPException(status_code=503, detail=f"query service unavailable: {exc}") from exc
    except Exception as exc:
        logger.exception("answer_stream failed", extra={"query": req.query, "top_k": req.top_k})
        raise HTTPException(status_code=500, detail=f"query failed: {exc}") from exc

    async def _gen():
        for ch in result.answer:
            yield f"data: {json.dumps({'type': 'token', 'value': ch})}\n\n"
            await asyncio.sleep(0.01)
        yield f"data: {json.dumps({'type': 'meta', 'citations': result.citations, 'trace_id': result.trace_id})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")
