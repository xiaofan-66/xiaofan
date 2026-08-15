"""Small local vector search backed by SQLite and NumPy."""

from __future__ import annotations

import json
from typing import Sequence

import numpy as np

from personal_rag.database import Database
from personal_rag.schemas import RetrievedChunk


class LocalVectorStore:
    def __init__(self, database: Database, embedding_version: str) -> None:
        self.database = database
        self.embedding_version = embedding_version

    def search(
        self,
        query_vector: np.ndarray,
        *,
        knowledge_base_id: str,
        document_ids: Sequence[str] | None = None,
        top_k: int = 5,
        score_threshold: float = 0.08,
    ) -> list[RetrievedChunk]:
        rows = self.database.fetch_searchable_chunks(
            knowledge_base_id=knowledge_base_id,
            embedding_version=self.embedding_version,
            document_ids=document_ids,
        )
        if not rows:
            return []

        query = np.asarray(query_vector, dtype=np.float32).reshape(-1)
        query_norm = float(np.linalg.norm(query))
        if not query_norm:
            return []
        query = query / query_norm

        compatible_rows = [row for row in rows if int(row["embedding_dim"]) == query.size]
        if not compatible_rows:
            return []
        matrix = np.vstack(
            [np.frombuffer(row["embedding"], dtype=np.float32, count=query.size) for row in compatible_rows]
        )
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        matrix = np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms != 0)
        scores = matrix @ query
        order = np.argsort(scores)[::-1]

        results: list[RetrievedChunk] = []
        for index in order:
            score = float(scores[index])
            if score < score_threshold:
                continue
            row = compatible_rows[int(index)]
            try:
                metadata = json.loads(row.get("metadata_json") or "{}")
            except json.JSONDecodeError:
                metadata = {}
            results.append(
                RetrievedChunk(
                    chunk_id=str(row["id"]),
                    document_id=str(row["document_id"]),
                    filename=str(row["filename"]),
                    content=str(row["content"]),
                    page_number=row.get("page_number"),
                    section_title=row.get("section_title"),
                    score=score,
                    metadata=metadata,
                )
            )
            if len(results) >= max(1, top_k):
                break
        return results
