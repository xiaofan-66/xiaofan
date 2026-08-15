from pathlib import Path

from fastapi.testclient import TestClient

from personal_rag.api.main import create_app
from personal_rag.config import load_settings


def client_for(tmp_path: Path) -> TestClient:
    return TestClient(create_app(load_settings(data_dir=tmp_path)))


def test_html_and_health_are_served(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        health = client.get("/health/ready")
        assert health.status_code == 200
        assert health.json()["status"] == "ready"
        assert health.json()["ocr_ready"] is False
        page = client.get("/")
        assert page.status_code == 200
        assert "Personal RAG" in page.text
        assert 'id="ocr-base-url"' in page.text
        assert 'id="conversation-list"' in page.text
        assert ".docx" in page.text


def test_upload_chat_file_and_delete_flow(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        upload = client.post(
            "/api/documents/upload",
            data={"knowledge_base_id": "default"},
            files={"files": ("guide.txt", "资料助手会显示引用来源。".encode(), "text/plain")},
        )
        assert upload.status_code == 200, upload.text
        document = upload.json()["items"][0]
        assert document["status"] == "ready"

        answer = client.post(
            "/api/chat",
            json={"question": "资料助手会显示什么？", "knowledge_base_id": "default"},
        )
        assert answer.status_code == 200, answer.text
        payload = answer.json()
        assert payload["no_recall"] is False
        assert payload["citations"][0]["filename"] == "guide.txt"

        source = client.get(f"/api/documents/{document['id']}/file")
        assert source.status_code == 200

        deleted = client.delete(f"/api/documents/{document['id']}")
        assert deleted.status_code == 200
        assert client.get("/api/documents?knowledge_base_id=default").json()["items"] == []


def test_settings_endpoint_masks_secret(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        saved = client.post(
            "/api/settings",
            json={
                "llm_base_url": "http://127.0.0.1:9999/v1",
                "llm_model": "local",
                "llm_api_key": "secret-value",
                "ocr_base_url": "http://127.0.0.1:9998/v1",
                "ocr_model": "vision",
                "ocr_api_key": "ocr-secret-value",
            },
        )
        assert saved.status_code == 200
        body = saved.json()["settings"]
        assert body["has_api_key"] is True
        assert body["has_ocr_api_key"] is True
        assert body["ocr_ready"] is True
        assert "secret-value" not in saved.text
        assert "ocr-secret-value" not in saved.text
        status = client.get("/api/settings/status").text
        assert "secret-value" not in status
        assert "ocr-secret-value" not in status


def test_mixed_multi_file_upload_uses_each_document_loader(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        upload = client.post(
            "/api/documents/upload",
            data={"knowledge_base_id": "default"},
            files=[
                ("files", ("guide.txt", "普通文本资料".encode(), "text/plain")),
                ("files", ("terms.csv", "术语,说明\nRAG,资料检索\n".encode(), "text/csv")),
            ],
        )

        assert upload.status_code == 200, upload.text
        items = upload.json()["items"]
        assert len(items) == 2
        assert {item["file_type"] for item in items} == {"txt", "csv"}
        assert all(item["status"] == "ready" for item in items)


def test_duplicate_upload_returns_clear_error(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        files = {"files": ("same.txt", b"same content", "text/plain")}
        assert client.post("/api/documents/upload", files=files).status_code == 200
        duplicate = client.post("/api/documents/upload", files=files)
        assert duplicate.status_code == 400
        assert duplicate.json()["errors"][0]["duplicate"] is True


def test_conversations_are_filtered_restored_and_deleted(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        default_chat = client.post(
            "/api/chat",
            json={"question": "默认知识库问题", "knowledge_base_id": "default"},
        )
        assert default_chat.status_code == 200
        default_id = default_chat.json()["conversation_id"]

        created = client.post(
            "/api/knowledge-bases",
            json={"name": "第二资料库", "description": "会话隔离测试"},
        )
        second_id = created.json()["item"]["id"]
        second_chat = client.post(
            "/api/chat",
            json={"question": "第二知识库问题", "knowledge_base_id": second_id},
        )
        assert second_chat.status_code == 200

        default_list = client.get("/api/conversations?knowledge_base_id=default").json()["items"]
        second_list = client.get(f"/api/conversations?knowledge_base_id={second_id}").json()["items"]
        assert [item["id"] for item in default_list] == [default_id]
        assert [item["id"] for item in second_list] == [second_chat.json()["conversation_id"]]

        messages = client.get(f"/api/conversations/{default_id}/messages")
        assert messages.status_code == 200
        assert [item["role"] for item in messages.json()["items"]] == ["user", "assistant"]

        deleted = client.delete(f"/api/conversations/{default_id}")
        assert deleted.status_code == 200
        assert client.get(f"/api/conversations/{default_id}/messages").status_code == 404
