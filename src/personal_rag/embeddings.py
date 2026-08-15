"""Embedding providers with a dependency-light local default."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol, Sequence

import numpy as np

from personal_rag.config import Settings


ASCII_WORD = re.compile(r"[a-zA-Z0-9_+#.-]+")
CHINESE_RUN = re.compile(r"[\u3400-\u9fff]+")


class Embedder(Protocol):
    version: str
    dimension: int

    def encode(self, texts: Sequence[str]) -> list[np.ndarray]: ...


class HashingEmbedder:
    """Deterministic character/word hashing for a zero-configuration demo.

    It is intentionally simple. Users can switch to an OpenAI-compatible
    embedding model from the settings page for stronger semantic retrieval.
    """

    def __init__(self, dimension: int = 768, model_name: str = "hashing-char-v1") -> None:
        self.dimension = max(64, int(dimension))
        self.model_name = model_name
        self.version = f"hash:{self.model_name}:{self.dimension}"

    @staticmethod
    def _features(text: str) -> list[str]:
        normalized = " ".join(text.lower().split())
        features = ASCII_WORD.findall(normalized)
        for run in CHINESE_RUN.findall(normalized):
            features.extend(run)
            for width in (2, 3):
                features.extend(run[index:index + width] for index in range(max(0, len(run) - width + 1)))
        return [feature for feature in features if feature]

    def _encode_one(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dimension, dtype=np.float32)
        counts: dict[str, int] = {}
        for feature in self._features(text):
            counts[feature] = counts.get(feature, 0) + 1
        for feature, count in counts.items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            raw = int.from_bytes(digest, "little", signed=False)
            index = raw % self.dimension
            sign = 1.0 if ((raw >> 8) & 1) == 0 else -1.0
            vector[index] += sign * (1.0 + math.log(count))
        norm = float(np.linalg.norm(vector))
        if norm:
            vector /= norm
        return vector

    def encode(self, texts: Sequence[str]) -> list[np.ndarray]:
        return [self._encode_one(text) for text in texts]


class OpenAIEmbedder:
    def __init__(self, settings: Settings) -> None:
        if not settings.llm_base_url:
            raise ValueError("使用 OpenAI-compatible Embedding 前需要配置 API Base URL")
        if not settings.embedding_model:
            raise ValueError("Embedding 模型名称不能为空")
        from openai import OpenAI

        self.client = OpenAI(
            api_key=settings.llm_api_key or "local",
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
        )
        self.model_name = settings.embedding_model
        self.dimension = settings.embedding_dimension
        self.version = f"openai:{self.model_name}:{self.dimension}"

    def encode(self, texts: Sequence[str]) -> list[np.ndarray]:
        if not texts:
            return []
        response = self.client.embeddings.create(model=self.model_name, input=list(texts))
        vectors = [np.asarray(item.embedding, dtype=np.float32) for item in response.data]
        if vectors:
            self.dimension = int(vectors[0].size)
            self.version = f"openai:{self.model_name}:{self.dimension}"
        normalized = []
        for vector in vectors:
            norm = float(np.linalg.norm(vector))
            normalized.append(vector / norm if norm else vector)
        return normalized


def create_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "openai":
        return OpenAIEmbedder(settings)
    return HashingEmbedder(settings.embedding_dimension, settings.embedding_model)
