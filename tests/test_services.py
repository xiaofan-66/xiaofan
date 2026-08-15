from pathlib import Path

import pytest

from personal_rag.config import load_settings, save_local_settings
from personal_rag.database import Database
from personal_rag.embeddings import create_embedder
from personal_rag.services.document_service import DocumentService, DuplicateDocumentError
from personal_rag.services.rag_service import RAGService


def build_services(tmp_path: Path):
    settings = load_settings(data_dir=tmp_path)
    database = Database(settings.database_path)
    database.ensure_schema()
    embedder = create_embedder(settings)
    return settings, database, DocumentService(settings, database, embedder), RAGService(settings, database, embedder)


def test_ingest_query_and_delete_document(tmp_path: Path) -> None:
    _settings, database, documents, rag = build_services(tmp_path)
    document = documents.ingest_bytes(
        filename="notes.md",
        content="# 项目说明\nPersonal RAG 是本地个人资料助手，可以根据上传内容回答问题。".encode(),
    )
    assert document["status"] == "ready"
    assert document["chunk_count"] == 1
    stored_path = Path(document["file_path"])
    assert stored_path.exists()

    result = rag.ask("Personal RAG 是什么？")
    assert result.no_recall is False
    assert result.answer_mode == "extractive"
    assert result.citations[0].filename == "notes.md"
    assert database.health()["chunks"] == 1

    assert documents.delete_document(document["id"]) is True
    assert database.health()["chunks"] == 0
    assert not stored_path.exists()


def test_duplicate_document_is_rejected(tmp_path: Path) -> None:
    _settings, _database, documents, _rag = build_services(tmp_path)
    payload = "重复资料".encode()
    documents.ingest_bytes(filename="one.txt", content=payload)
    with pytest.raises(DuplicateDocumentError):
        documents.ingest_bytes(filename="two.txt", content=payload)


def test_filename_cannot_escape_upload_directory(tmp_path: Path) -> None:
    settings, database, documents, _rag = build_services(tmp_path)
    result = documents.ingest_bytes(filename="../../secret.txt", content="安全内容".encode())
    stored = database.get_document(result["id"])
    assert stored is not None
    assert Path(stored["file_path"]).resolve().is_relative_to(settings.uploads_dir.resolve())
    assert stored["filename"] == "secret.txt"


def test_local_settings_never_return_api_keys(tmp_path: Path) -> None:
    path = tmp_path / "runtime" / "settings.json"
    visible = save_local_settings(
        path,
        {
            "llm_api_key": "super-secret-key",
            "llm_model": "demo",
            "ocr_api_key": "ocr-super-secret-key",
            "ocr_model": "vision",
        },
    )
    assert "llm_api_key" not in visible
    assert "ocr_api_key" not in visible
    settings = load_settings(data_dir=tmp_path)
    assert settings.llm_api_key == "super-secret-key"
    assert settings.ocr_api_key == "ocr-super-secret-key"
    assert "super-secret-key" not in str(settings.public_dict())
    assert "ocr-super-secret-key" not in str(settings.public_dict())
