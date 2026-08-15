"""Load PDF, Markdown, and plain-text study materials."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from personal_rag.schemas import PageText


SUPPORTED_EXTENSIONS = {".pdf", ".md", ".markdown", ".txt"}


def _read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"无法识别文本编码：{path.name}")


def _load_pdf(path: Path) -> list[PageText]:
    try:
        reader = PdfReader(str(path))
    except Exception as error:
        raise ValueError(f"PDF 无法打开：{error}") from error
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception as error:
            raise ValueError("暂不支持需要密码的 PDF") from error
        if not unlocked:
            raise ValueError("暂不支持需要密码的 PDF")

    pages: list[PageText] = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            content = (page.extract_text() or "").strip()
        except Exception:
            content = ""
        if content:
            pages.append(PageText(content=content, page_number=page_number))
    if not pages:
        raise ValueError("PDF 中没有提取到文本；扫描版 PDF 需要先进行 OCR")
    return pages


def load_document(path: str | Path) -> list[PageText]:
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件类型：{suffix or '无扩展名'}")
    if suffix == ".pdf":
        return _load_pdf(file_path)
    content = _read_text(file_path).strip()
    if not content:
        raise ValueError("文件内容为空")
    return [PageText(content=content)]
