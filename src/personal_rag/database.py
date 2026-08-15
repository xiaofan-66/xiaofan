"""SQLite persistence for documents, chunks, and conversations."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator, Mapping, Sequence
from uuid import uuid4

import numpy as np


MAX_CONVERSATION_ROUNDS = 5
MESSAGES_PER_ROUND = 2


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def ensure_schema(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS knowledge_bases (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    knowledge_base_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    stored_name TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_hash TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT NOT NULL DEFAULT '',
                    page_count INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    embedding_version TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (knowledge_base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE,
                    UNIQUE (knowledge_base_id, file_hash)
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    knowledge_base_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    page_number INTEGER,
                    section_title TEXT,
                    content TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    embedding_version TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE,
                    FOREIGN KEY (knowledge_base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_knowledge_base ON chunks(knowledge_base_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    knowledge_base_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (knowledge_base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    citations_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, created_at);
                """
            )
        self.ensure_default_knowledge_base()
        self.prune_all_conversations()

    def ensure_default_knowledge_base(self) -> dict[str, Any]:
        with self.connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO knowledge_bases(id, name, description, created_at) VALUES (?, ?, ?, ?)",
                ("default", "我的资料", "默认个人资料库", utc_now()),
            )
            row = connection.execute("SELECT * FROM knowledge_bases WHERE id = 'default'").fetchone()
        return dict(row) if row else {}

    def create_knowledge_base(self, name: str, description: str = "") -> dict[str, Any]:
        knowledge_base_id = uuid4().hex
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO knowledge_bases(id, name, description, created_at) VALUES (?, ?, ?, ?)",
                (knowledge_base_id, name.strip(), description.strip(), utc_now()),
            )
            row = connection.execute("SELECT * FROM knowledge_bases WHERE id = ?", (knowledge_base_id,)).fetchone()
        return dict(row) if row else {}

    def list_knowledge_bases(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT kb.*, COUNT(d.id) AS document_count
                FROM knowledge_bases kb
                LEFT JOIN documents d ON d.knowledge_base_id = kb.id
                GROUP BY kb.id
                ORDER BY CASE WHEN kb.id = 'default' THEN 0 ELSE 1 END, kb.created_at
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def get_knowledge_base(self, knowledge_base_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM knowledge_bases WHERE id = ?", (knowledge_base_id,)).fetchone()
        return dict(row) if row else None

    def find_document_by_hash(self, knowledge_base_id: str, file_hash: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE knowledge_base_id = ? AND file_hash = ?",
                (knowledge_base_id, file_hash),
            ).fetchone()
        return dict(row) if row else None

    def create_document(self, document: Mapping[str, Any]) -> dict[str, Any]:
        now = utc_now()
        values = {
            "id": document.get("id") or uuid4().hex,
            "knowledge_base_id": document["knowledge_base_id"],
            "filename": document["filename"],
            "stored_name": document["stored_name"],
            "file_type": document["file_type"],
            "file_path": document["file_path"],
            "file_hash": document["file_hash"],
            "size_bytes": int(document["size_bytes"]),
            "status": document.get("status", "processing"),
            "created_at": now,
            "updated_at": now,
        }
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO documents(
                    id, knowledge_base_id, filename, stored_name, file_type, file_path,
                    file_hash, size_bytes, status, created_at, updated_at
                ) VALUES (
                    :id, :knowledge_base_id, :filename, :stored_name, :file_type, :file_path,
                    :file_hash, :size_bytes, :status, :created_at, :updated_at
                )
                """,
                values,
            )
            row = connection.execute("SELECT * FROM documents WHERE id = ?", (values["id"],)).fetchone()
        return dict(row) if row else {}

    def update_document(self, document_id: str, **updates: Any) -> dict[str, Any] | None:
        allowed = {"status", "error_message", "page_count", "chunk_count", "embedding_version"}
        cleaned = {key: value for key, value in updates.items() if key in allowed}
        if not cleaned:
            return self.get_document(document_id)
        cleaned["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in cleaned)
        with self.connect() as connection:
            connection.execute(
                f"UPDATE documents SET {assignments} WHERE id = ?",
                (*cleaned.values(), document_id),
            )
            row = connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        return dict(row) if row else None

    def get_document(self, document_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        return dict(row) if row else None

    def list_documents(self, knowledge_base_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM documents"
        parameters: Sequence[Any] = ()
        if knowledge_base_id:
            sql += " WHERE knowledge_base_id = ?"
            parameters = (knowledge_base_id,)
        sql += " ORDER BY created_at DESC"
        with self.connect() as connection:
            rows = connection.execute(sql, parameters).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, document_id: str) -> dict[str, Any] | None:
        document = self.get_document(document_id)
        if not document:
            return None
        with self.connect() as connection:
            connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        return document

    def replace_chunks(
        self,
        *,
        document_id: str,
        knowledge_base_id: str,
        chunks: Sequence[Mapping[str, Any]],
        embeddings: Sequence[np.ndarray],
        embedding_version: str,
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Chunk 数量和向量数量不一致")
        rows: list[tuple[Any, ...]] = []
        for chunk, embedding in zip(chunks, embeddings):
            vector = np.asarray(embedding, dtype=np.float32).reshape(-1)
            rows.append(
                (
                    str(chunk.get("id") or uuid4().hex),
                    document_id,
                    knowledge_base_id,
                    int(chunk["chunk_index"]),
                    chunk.get("page_number"),
                    chunk.get("section_title"),
                    str(chunk["content"]),
                    vector.tobytes(),
                    int(vector.size),
                    embedding_version,
                    json.dumps(chunk.get("metadata") or {}, ensure_ascii=False),
                )
            )
        with self.connect() as connection:
            connection.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            connection.executemany(
                """
                INSERT INTO chunks(
                    id, document_id, knowledge_base_id, chunk_index, page_number,
                    section_title, content, embedding, embedding_dim,
                    embedding_version, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def fetch_searchable_chunks(
        self,
        *,
        knowledge_base_id: str,
        embedding_version: str,
        document_ids: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["c.knowledge_base_id = ?", "c.embedding_version = ?", "d.status = 'ready'"]
        parameters: list[Any] = [knowledge_base_id, embedding_version]
        if document_ids:
            placeholders = ",".join("?" for _ in document_ids)
            clauses.append(f"c.document_id IN ({placeholders})")
            parameters.extend(document_ids)
        sql = f"""
            SELECT c.*, d.filename
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE {' AND '.join(clauses)}
        """
        with self.connect() as connection:
            rows = connection.execute(sql, parameters).fetchall()
        return [dict(row) for row in rows]

    def create_conversation(self, knowledge_base_id: str, title: str) -> dict[str, Any]:
        conversation_id = uuid4().hex
        now = utc_now()
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO conversations(id, title, knowledge_base_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (conversation_id, title.strip()[:80] or "新对话", knowledge_base_id, now, now),
            )
            row = connection.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        return dict(row) if row else {}

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _prune_conversation(
        connection: sqlite3.Connection,
        conversation_id: str,
        max_rounds: int = MAX_CONVERSATION_ROUNDS,
    ) -> int:
        keep_messages = max(1, max_rounds) * MESSAGES_PER_ROUND
        cursor = connection.execute(
            """
            DELETE FROM messages
            WHERE conversation_id = ?
              AND id NOT IN (
                  SELECT id FROM messages
                  WHERE conversation_id = ?
                  ORDER BY created_at DESC, rowid DESC
                  LIMIT ?
              )
            """,
            (conversation_id, conversation_id, keep_messages),
        )
        return cursor.rowcount

    def prune_all_conversations(self, max_rounds: int = MAX_CONVERSATION_ROUNDS) -> int:
        removed = 0
        with self.connect() as connection:
            conversation_ids = connection.execute("SELECT id FROM conversations").fetchall()
            for row in conversation_ids:
                removed += self._prune_conversation(connection, str(row["id"]), max_rounds)
        return removed

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        citations: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        message_id = uuid4().hex
        now = utc_now()
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO messages(id, conversation_id, role, content, citations_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (message_id, conversation_id, role, content, json.dumps(list(citations or []), ensure_ascii=False), now),
            )
            connection.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
            if role == "assistant":
                self._prune_conversation(connection, conversation_id)
            row = connection.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        result = dict(row) if row else {}
        if result:
            result["citations"] = json.loads(result.pop("citations_json", "[]"))
        return result

    def list_messages(self, conversation_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM (
                    SELECT * FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                ) recent_messages
                ORDER BY created_at ASC
                """,
                (conversation_id, max(1, min(500, limit))),
            ).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["citations"] = json.loads(item.pop("citations_json", "[]"))
            results.append(item)
        return results

    def list_conversations(
        self,
        knowledge_base_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        where = "WHERE c.knowledge_base_id = ?" if knowledge_base_id else ""
        parameters: list[Any] = [knowledge_base_id] if knowledge_base_id else []
        parameters.append(max(1, min(200, limit)))
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT c.*, COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                {where}
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_conversation(self, conversation_id: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        return cursor.rowcount > 0

    def health(self) -> dict[str, Any]:
        with self.connect() as connection:
            document_count = connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            chunk_count = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            ready_count = connection.execute("SELECT COUNT(*) FROM documents WHERE status = 'ready'").fetchone()[0]
        return {
            "status": "ok",
            "database": str(self.path),
            "documents": int(document_count),
            "ready_documents": int(ready_count),
            "chunks": int(chunk_count),
        }
