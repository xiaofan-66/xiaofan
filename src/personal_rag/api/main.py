"""FastAPI backend and static HTML host for rag学习助手."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from personal_rag.api.schemas import ChatRequest, KnowledgeBaseCreate, SettingsUpdate
from personal_rag.config import Settings, load_settings, save_local_settings
from personal_rag.database import Database
from personal_rag.embeddings import Embedder, create_embedder
from personal_rag.generation import AnswerGenerator
from personal_rag.services.document_service import DocumentService, DuplicateDocumentError
from personal_rag.services.rag_service import RAGService


logger = logging.getLogger(__name__)
WEB_DIR = Path(__file__).resolve().parents[1] / "web"


@dataclass
class Runtime:
    settings: Settings
    database: Database
    embedder: Embedder
    documents: DocumentService
    rag: RAGService


def build_runtime(settings: Settings) -> Runtime:
    settings.ensure_directories()
    database = Database(settings.database_path)
    database.ensure_schema()
    embedder = create_embedder(settings)
    documents = DocumentService(settings, database, embedder)
    rag = RAGService(settings, database, embedder, AnswerGenerator(settings))
    return Runtime(settings=settings, database=database, embedder=embedder, documents=documents, rag=rag)


def create_app(settings: Settings | None = None) -> FastAPI:
    application = FastAPI(
        title="rag学习助手",
        description="本地学习资料助手",
        version="0.1.0",
    )
    application.state.runtime = build_runtime(settings or load_settings())

    def runtime() -> Runtime:
        return application.state.runtime

    @application.exception_handler(DuplicateDocumentError)
    async def duplicate_handler(_request: Any, error: DuplicateDocumentError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"error": "duplicate_document", "message": str(error), "document": error.document},
        )

    @application.exception_handler(ValueError)
    async def value_error_handler(_request: Any, error: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"error": "invalid_request", "message": str(error)})

    @application.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "service": "rag-learning-assistant"}

    @application.get("/health/ready")
    def health_ready() -> dict[str, Any]:
        current = runtime()
        return {
            "status": "ready",
            "database": current.database.health(),
            "llm_ready": current.settings.llm_ready,
            "ocr_ready": current.settings.ocr_ready,
            "ocr_model": current.settings.ocr_model,
            "embedding_provider": current.settings.embedding_provider,
            "embedding_version": current.embedder.version,
        }

    @application.get("/api/settings/status")
    def settings_status() -> dict[str, Any]:
        return runtime().settings.public_dict()

    @application.post("/api/settings")
    def update_settings(payload: SettingsUpdate) -> dict[str, Any]:
        current = runtime()
        previous_ocr_version = current.settings.ocr_version
        updates = payload.model_dump(exclude_none=True)
        save_local_settings(current.settings.local_settings_path, updates)
        refreshed = load_settings(data_dir=current.settings.data_dir)
        application.state.runtime = build_runtime(refreshed)
        return {
            "message": "设置已保存",
            "settings": application.state.runtime.settings.public_dict(),
            "reindex_required": any(
                document.get("needs_reindex")
                for document in application.state.runtime.documents.list_documents()
            ),
            "ocr_settings_changed": previous_ocr_version != refreshed.ocr_version,
        }

    @application.get("/api/knowledge-bases")
    def list_knowledge_bases() -> dict[str, Any]:
        return {"items": runtime().database.list_knowledge_bases()}

    @application.post("/api/knowledge-bases")
    def create_knowledge_base(payload: KnowledgeBaseCreate) -> dict[str, Any]:
        try:
            item = runtime().database.create_knowledge_base(payload.name, payload.description)
        except Exception as error:
            if "UNIQUE" in str(error).upper():
                raise HTTPException(status_code=409, detail="知识库名称已存在") from error
            raise
        return {"item": item}

    @application.get("/api/documents")
    def list_documents(knowledge_base_id: str | None = None) -> dict[str, Any]:
        return {"items": runtime().documents.list_documents(knowledge_base_id)}

    @application.post("/api/documents/upload")
    async def upload_documents(
        files: list[UploadFile] = File(...),
        knowledge_base_id: str = Form("default"),
    ) -> dict[str, Any]:
        if len(files) > 20:
            raise HTTPException(status_code=400, detail="一次最多上传 20 个文件")
        items = []
        errors = []
        for upload in files:
            try:
                maximum = runtime().settings.max_file_size_mb * 1024 * 1024
                content = await upload.read(maximum + 1)
                item = runtime().documents.ingest_bytes(
                    filename=upload.filename or "document",
                    content=content,
                    knowledge_base_id=knowledge_base_id,
                )
                item = dict(item)
                item.pop("file_path", None)
                item.pop("file_hash", None)
                items.append(item)
            except DuplicateDocumentError as error:
                errors.append({"filename": upload.filename, "message": str(error), "duplicate": True})
            except Exception as error:
                logger.exception("Document upload failed filename=%s", upload.filename)
                errors.append({"filename": upload.filename, "message": str(error), "duplicate": False})
            finally:
                await upload.close()
        if not items and errors:
            return JSONResponse(status_code=400, content={"items": [], "errors": errors})
        return {"items": items, "errors": errors}

    @application.delete("/api/documents/{document_id}")
    def delete_document(document_id: str) -> dict[str, Any]:
        if not runtime().documents.delete_document(document_id):
            raise HTTPException(status_code=404, detail="资料不存在")
        return {"deleted": True, "document_id": document_id}

    @application.post("/api/documents/{document_id}/reindex")
    def reindex_document(document_id: str) -> dict[str, Any]:
        item = runtime().documents.index_document(document_id)
        item = dict(item)
        item.pop("file_path", None)
        item.pop("file_hash", None)
        return {"item": item}

    @application.get("/api/documents/{document_id}/file")
    def get_document_file(document_id: str) -> FileResponse:
        current = runtime()
        document = current.database.get_document(document_id)
        if not document:
            raise HTTPException(status_code=404, detail="资料不存在")
        path = Path(document["file_path"]).resolve()
        if not path.is_relative_to(current.settings.uploads_dir.resolve()) or not path.exists():
            raise HTTPException(status_code=404, detail="资料文件不存在")
        return FileResponse(path, filename=document["filename"])

    @application.post("/api/chat")
    def chat(payload: ChatRequest) -> dict[str, Any]:
        result = runtime().rag.ask(
            payload.question,
            knowledge_base_id=payload.knowledge_base_id,
            document_ids=payload.document_ids,
            conversation_id=payload.conversation_id,
            top_k=payload.top_k,
        )
        return result.as_dict()

    @application.get("/api/conversations")
    def list_conversations(knowledge_base_id: str | None = None) -> dict[str, Any]:
        return {"items": runtime().database.list_conversations(knowledge_base_id=knowledge_base_id)}

    @application.get("/api/conversations/{conversation_id}/messages")
    def list_messages(conversation_id: str) -> dict[str, Any]:
        if not runtime().database.get_conversation(conversation_id):
            raise HTTPException(status_code=404, detail="对话不存在")
        return {"items": runtime().database.list_messages(conversation_id, limit=500)}

    @application.delete("/api/conversations/{conversation_id}")
    def delete_conversation(conversation_id: str) -> dict[str, Any]:
        if not runtime().database.delete_conversation(conversation_id):
            raise HTTPException(status_code=404, detail="对话不存在")
        return {"deleted": True, "conversation_id": conversation_id}

    if WEB_DIR.exists():
        application.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")

        @application.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

    return application


app = create_app()
