from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class RawDocument:
    source_id: str
    source_type: str
    source_uri: str
    source_name: str
    file_ext: str
    content_type: str
    mime_type: str
    checksum: str
    size_bytes: int
    last_modified: datetime | None
    ingested_at: datetime | None
    raw_text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedBlock:
    page_no: int
    block_type: str
    text: str
    heading_level: int = 0
    line_no_start: int = 0
    line_no_end: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedDocument:
    source_id: str
    doc_type: str
    title: str
    language: str
    page_items: list[ParsedBlock]
    parse_status: str
    parse_error: str = ""
    parser_name: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class CleanedBlock:
    block_id: str
    block_type: str
    text: str
    page_no: int
    line_no_start: int
    line_no_end: int
    section_hint: str = ""
    drop_reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CleanedDocument:
    source_id: str
    title: str
    cleaned_blocks: list[CleanedBlock]
    cleaning_rules: list[str]
    cleaning_log: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Section:
    section_id: str
    parent_section_id: str | None
    section_path: str
    heading_level: int
    heading_text: str
    content_blocks: list[CleanedBlock]
    child_section_ids: list[str] = field(default_factory=list)
    content_block_ids: list[str] = field(default_factory=list)
    page_range: tuple[int, int] = (1, 1)
    block_types: list[str] = field(default_factory=list)
    source_spans: list[str] = field(default_factory=list)


@dataclass
class StructuredDocument:
    doc_id: str
    source_id: str
    title: str
    sections: list[Section]
    outline: list[str]
    doc_metadata: dict[str, str]
    body_items: list[CleanedBlock] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)
    furniture: list[CleanedBlock] = field(default_factory=list)
    structure_warnings: list[str] = field(default_factory=list)
    provenance_summary: dict[str, Any] = field(default_factory=dict)


@dataclass
class IndexChunk:
    chunk_id: str
    doc_id: str
    section_id: str
    chunk_index: int
    text: str
    token_count: int
    checksum: str
    page_range: tuple[int, int]
    section_path: str
    source_spans: list[str]


@dataclass
class RetrievedChunk:
    chunk: IndexChunk
    score: float


@dataclass
class AnswerResult:
    answer: str
    citations: list[str]
    trace_id: str
    retrieved_chunk_ids: list[str]
