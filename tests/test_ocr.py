from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from personal_rag.config import load_settings
from personal_rag.ocr import OpenAICompatibleOCR


class FakeCompletions:
    def __init__(self) -> None:
        self.request = None

    def create(self, **kwargs):
        self.request = kwargs
        message = SimpleNamespace(content="识别出来的文字")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_openai_compatible_ocr_builds_vision_request(tmp_path: Path) -> None:
    settings = replace(
        load_settings(data_dir=tmp_path),
        ocr_base_url="https://ocr.example.com/v1",
        ocr_api_key="manual-secret",
        ocr_model="vision-ocr",
    )
    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    ocr = OpenAICompatibleOCR(settings, client=client)

    result = ocr.extract_image(b"image-bytes", "image/png", source="课件第 1 页")

    assert result == "识别出来的文字"
    assert completions.request["model"] == "vision-ocr"
    content = completions.request["messages"][1]["content"]
    assert content[0]["type"] == "text"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
