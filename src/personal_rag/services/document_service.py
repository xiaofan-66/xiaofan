"""Safe local document ingestion and lifecycle management."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Any, Sequence
from uuid import uuid4

from personal_rag.config import Settings
from personal_rag.database import Database
from personal_rag.embeddings import Embedder
from personal_rag.ingestion import SUPPORTED_EXTENSIONS, chunk_pages, load_document
from personal_rag.ocr import OCRProvider, create_ocr_provider


SAFE_FILENAME = re.compile(r"[^\w\-.\u3400-\u9fff]+", re.UNICODE)


class DuplicateDocumentError(ValueError):
    def __init__(self, document: dict[str, Any]) -> None:
        super().__init__(f"资料已存在：{document.get('filename', '')}")
        self.document = document


class DocumentService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        embedder: Embedder,
        ocr: OCRProvider | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.embedder = embedder
        self.ocr = ocr if ocr is not None else create_ocr_provider(settings)

    @staticmethod
    def _safe_display_name(filename: str) -> str:
        name = Path(filename or "document").name.strip() or "document"
        return SAFE_FILENAME.sub("_", name)[:180]

    def ingest_bytes(self, *, filename: str, content: bytes, knowledge_base_id: str = "default") -> dict[str, Any]:
        if not self.database.get_knowledge_base(knowledge_base_id):
            raise ValueError("知识库不存在")
        safe_name = self._safe_display_name(filename)
        suffix = Path(safe_name).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            supported = "、".join(sorted(SUPPORTED_EXTENSIONS))
            raise ValueError(f"不支持的文件类型，仅支持：{supported}")
        if not content:
            raise ValueError("上传文件为空")
        maximum = self.settings.max_file_size_mb * 1024 * 1024
        if len(content) > maximum:
            raise ValueError(f"文件不能超过 {self.settings.max_file_size_mb} MB")

        file_hash = hashlib.sha256(content).hexdigest()
        duplicate = self.database.find_document_by_hash(knowledge_base_id, file_hash)
        if duplicate:
            raise DuplicateDocumentError(duplicate)

        document_id = uuid4().hex
        stored_name = f"{document_id}{suffix}"
        target_dir = self.settings.uploads_dir / knowledge_base_id
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / stored_name
        target_path.write_bytes(content)

        self.database.create_document(
            {
                "id": document_id,
                "knowledge_base_id": knowledge_base_id,
                "filename": safe_name,
                "stored_name": stored_name,
                "file_type": suffix.lstrip("."),
                "file_path": str(target_path),
                "file_hash": file_hash,
                "size_bytes": len(content),
                "status": "processing",
            }
        )
        return self.index_document(document_id)

    def _encode_in_batches(self, texts: Sequence[str], batch_size: int = 32) -> list[Any]:
        vectors = []
        for start in range(0, len(texts), batch_size):
            vectors.extend(self.embedder.encode(texts[start:start + batch_size]))
        return vectors

    def index_document(self, document_id: str) -> dict[str, Any]:
        document = self.database.get_document(document_id)
        if not document:
            raise ValueError("资料不存在")
        path = Path(document["file_path"])
        if not path.exists():
            return self.database.update_document(document_id, status="error", error_message="原始文件不存在") or document
        self.database.update_document(document_id, status="processing", error_message="")
        try:
            pages = load_document(path, ocr=self.ocr)
            chunks = chunk_pages(
                pages,
                max_chars=self.settings.chunk_size,
                overlap_chars=self.settings.chunk_overlap,
                markdown=path.suffix.lower() in {".md", ".markdown"},
            )
            if not chunks:
                raise ValueError("资料中没有可索引的文本")
            embeddings = self._encode_in_batches([chunk.content for chunk in chunks])
            rows = [
                {
                    "id": f"{document_id}:{chunk.chunk_index:05d}",
                    "chunk_index": chunk.chunk_index,
                    "page_number": chunk.page_number,
                    "section_title": chunk.section_title,
                    "content": chunk.content,
                    "metadata": chunk.metadata,
                }
                for chunk in chunks
            ]
            self.database.replace_chunks(
                document_id=document_id,
                knowledge_base_id=document["knowledge_base_id"],
                chunks=rows,
                embeddings=embeddings,
                embedding_version=self.embedder.version,
            )
            return self.database.update_document(
                document_id,
                status="ready",
                error_message="",
                page_count=max((page.page_number or 0 for page in pages), default=0),
                chunk_count=len(chunks),
                embedding_version=self.embedder.version,
            ) or document
        except Exception as error:
            self.database.update_document(document_id, status="error", error_message=str(error)[:500])
            raise

    def list_documents(self, knowledge_base_id: str | None = None) -> list[dict[str, Any]]:
        documents = self.database.list_documents(knowledge_base_id)
        for document in documents:
            document["needs_reindex"] = bool(
                document.get("status") == "ready"
                and document.get("embedding_version") != self.embedder.version
            )
            document.pop("file_path", None)
            document.pop("stored_name", None)
            document.pop("file_hash", None)
        return documents

    def delete_document(self, document_id: str) -> bool:
        document = self.database.delete_document(document_id)
        if not document:
            return False
        path = Path(document["file_path"])
        try:
            resolved = path.resolve()
            uploads_root = self.settings.uploads_dir.resolve()
            if resolved.is_relative_to(uploads_root) and resolved.exists():
                resolved.unlink()
        except OSError:
            pass
        return True
