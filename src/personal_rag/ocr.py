"""OpenAI-compatible OCR for scanned PDFs and image files."""

from __future__ import annotations

import base64
from typing import Any, Protocol

from personal_rag.config import Settings


OCR_SYSTEM_PROMPT = """你是一个只负责识别图片文字的 OCR 工具。
请按正常阅读顺序返回图片中能看清的文字，不要总结、解释或补写内容。
保留标题和段落；表格尽量使用 Markdown 表格或逐行文本表示。
如果图片中没有可识别文字，只返回：未识别到文字。"""


class OCRProvider(Protocol):
    version: str

    def extract_image(self, content: bytes, mime_type: str, *, source: str = "") -> str: ...


class OpenAICompatibleOCR:
    """Send image data to an OpenAI-compatible vision chat endpoint."""

    def __init__(self, settings: Settings, *, client: Any | None = None) -> None:
        if not settings.ocr_ready:
            raise ValueError("使用 OCR 前需要配置 OCR API Base URL 和模型名称")
        self.settings = settings
        self.version = settings.ocr_version
        self._client = client

    def _client_or_create(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self.settings.ocr_api_key or "local",
                base_url=self.settings.ocr_base_url,
                timeout=self.settings.ocr_timeout_seconds,
            )
        return self._client

    @staticmethod
    def _message_text(content: Any) -> str:
        if isinstance(content, str):
            return content.strip()
        if not isinstance(content, list):
            return ""
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
            else:
                text = getattr(item, "text", None)
            if text:
                parts.append(str(text))
        return "\n".join(parts).strip()

    def extract_image(self, content: bytes, mime_type: str, *, source: str = "") -> str:
        if not content:
            raise ValueError("OCR 图片内容为空")
        safe_mime = mime_type if mime_type.startswith("image/") else "image/png"
        encoded = base64.b64encode(content).decode("ascii")
        label = source.strip()[:200] or "当前图片"
        try:
            response = self._client_or_create().chat.completions.create(
                model=self.settings.ocr_model,
                messages=[
                    {"role": "system", "content": OCR_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"请识别这份资料中的文字。来源：{label}"},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{safe_mime};base64,{encoded}"},
                            },
                        ],
                    },
                ],
                temperature=0,
            )
        except Exception as error:
            raise RuntimeError(f"OCR 接口调用失败：{error}") from error
        text = self._message_text(response.choices[0].message.content)
        if not text or text == "未识别到文字。":
            raise ValueError(f"OCR 没有从 {label} 中识别到文字")
        return text


def create_ocr_provider(settings: Settings) -> OCRProvider | None:
    if not settings.ocr_ready:
        return None
    return OpenAICompatibleOCR(settings)
