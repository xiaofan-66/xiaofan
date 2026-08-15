"""Shared domain models for ingestion, retrieval, and generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PageText:
    content: str
    page_number: int | None = None
    section_title: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PreparedChunk:
    content: str
    page_number: int | None
    section_title: str | None
    chunk_index: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    document_id: str
    filename: str
    content: str
    page_number: int | None
    section_title: str | None
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Citation:
    citation_id: int
    document_id: str
    filename: str
    page_number: int | None
    section_title: str | None
    snippet: str
    score: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "citation_id": self.citation_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "snippet": self.snippet,
            "score": round(self.score, 6),
        }


@dataclass(frozen=True)
class RAGResult:
    answer: str
    citations: list[Citation]
    conversation_id: str
    retrieval_count: int
    highest_score: float | None
    answer_mode: str
    no_recall: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "citations": [citation.as_dict() for citation in self.citations],
            "conversation_id": self.conversation_id,
            "retrieval_count": self.retrieval_count,
            "highest_score": self.highest_score,
            "answer_mode": self.answer_mode,
            "no_recall": self.no_recall,
        }
