"""HTTP request schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    knowledge_base_id: str = "default"
    document_ids: list[str] | None = None
    conversation_id: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class SettingsUpdate(BaseModel):
    llm_base_url: str | None = Field(default=None, max_length=500)
    llm_api_key: str | None = Field(default=None, max_length=1000)
    llm_model: str | None = Field(default=None, max_length=200)
    ocr_base_url: str | None = Field(default=None, max_length=500)
    ocr_api_key: str | None = Field(default=None, max_length=1000)
    ocr_model: str | None = Field(default=None, max_length=200)
    embedding_provider: Literal["hash", "openai"] | None = None
    embedding_model: str | None = Field(default=None, max_length=200)
    embedding_dimension: int | None = Field(default=None, ge=64, le=8192)
    top_k: int | None = Field(default=None, ge=1, le=20)
    score_threshold: float | None = Field(default=None, ge=-1, le=1)
    max_file_size_mb: int | None = Field(default=None, ge=1, le=200)
