"""Format-specific loaders for study documents and OCR images."""

from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path
import re
from typing import Callable

from pypdf import PdfReader

from personal_rag.ocr import OCRProvider
from personal_rag.schemas import PageText


PDF_EXTENSIONS = {".pdf"}
MARKDOWN_EXTENSIONS = {".md", ".markdown"}
TEXT_EXTENSIONS = {".txt"}
WORD_EXTENSIONS = {".docx"}
PRESENTATION_EXTENSIONS = {".pptx"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".xlsm"}
TABULAR_TEXT_EXTENSIONS = {".csv", ".tsv"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_EXTENSIONS = (
    PDF_EXTENSIONS
    | MARKDOWN_EXTENSIONS
    | TEXT_EXTENSIONS
    | WORD_EXTENSIONS
    | PRESENTATION_EXTENSIONS
    | SPREADSHEET_EXTENSIONS
    | TABULAR_TEXT_EXTENSIONS
    | IMAGE_EXTENSIONS
)

IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
MIN_NATIVE_TEXT_CHARS = 20
HEADING_STYLE = re.compile(r"^(heading|标题)\s*\d*", re.IGNORECASE)


def _read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"无法识别文本编码：{path.name}")


def _load_text(path: Path, _ocr: OCRProvider | None) -> list[PageText]:
    content = _read_text(path).strip()
    if not content:
        raise ValueError("文件内容为空")
    source_type = "markdown" if path.suffix.lower() in MARKDOWN_EXTENSIONS else "text"
    return [PageText(content=content, metadata={"source_type": source_type, "extraction": "text"})]


def _pdf_page_image(document: object, page_index: int) -> bytes:
    page = document.load_page(page_index)  # type: ignore[attr-defined]
    pixmap = page.get_pixmap(dpi=144, alpha=False)
    return pixmap.tobytes("png")


def _load_pdf(path: Path, ocr: OCRProvider | None) -> list[PageText]:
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

    rendered_pdf = None
    pages: list[PageText] = []
    try:
        for page_index, page in enumerate(reader.pages):
            page_number = page_index + 1
            try:
                content = (page.extract_text() or "").strip()
            except Exception:
                content = ""
            extraction = "text"
            visible_chars = len("".join(content.split()))
            if visible_chars < MIN_NATIVE_TEXT_CHARS and ocr is not None:
                if rendered_pdf is None:
                    try:
                        import pymupdf

                        rendered_pdf = pymupdf.open(str(path))
                    except Exception as error:
                        raise ValueError(f"PDF 页面无法转换成 OCR 图片：{error}") from error
                image = _pdf_page_image(rendered_pdf, page_index)
                content = ocr.extract_image(
                    image,
                    "image/png",
                    source=f"{path.name} 第 {page_number} 页",
                ).strip()
                extraction = "ocr"
            if content:
                pages.append(
                    PageText(
                        content=content,
                        page_number=page_number,
                        metadata={"source_type": "pdf", "extraction": extraction},
                    )
                )
    finally:
        if rendered_pdf is not None:
            rendered_pdf.close()
    if not pages:
        if ocr is None:
            raise ValueError("PDF 中没有提取到文字；请先在设置中配置 OCR 接口后重新索引")
        raise ValueError("PDF 中没有可索引的文字")
    return pages


def _table_lines(table: object) -> list[str]:
    lines: list[str] = []
    for row in table.rows:  # type: ignore[attr-defined]
        cells = [" ".join(str(cell.text).split()) for cell in row.cells]
        while cells and not cells[-1]:
            cells.pop()
        if any(cells):
            lines.append(" | ".join(cells))
    return lines


def _load_docx(path: Path, _ocr: OCRProvider | None) -> list[PageText]:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = Document(str(path))
    except Exception as error:
        raise ValueError(f"Word 文档无法打开：{error}") from error

    blocks = document.iter_inner_content() if hasattr(document, "iter_inner_content") else [*document.paragraphs, *document.tables]
    pages: list[PageText] = []
    current_title: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        content = "\n".join(buffer).strip()
        if content:
            pages.append(
                PageText(
                    content=content,
                    section_title=current_title,
                    metadata={"source_type": "docx", "extraction": "office_text"},
                )
            )
        buffer.clear()

    for block in blocks:
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            style_name = str(getattr(block.style, "name", "") or "")
            style_id = str(getattr(block.style, "style_id", "") or "")
            if HEADING_STYLE.match(style_name) or style_id.lower().startswith("heading"):
                flush()
                current_title = text
            else:
                buffer.append(text)
        elif isinstance(block, Table):
            table_text = "\n".join(_table_lines(block)).strip()
            if table_text:
                buffer.append(table_text)
    flush()
    if not pages:
        raise ValueError("Word 文档中没有可索引的文字")
    return pages


def _load_pptx(path: Path, ocr: OCRProvider | None) -> list[PageText]:
    try:
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        presentation = Presentation(str(path))
    except Exception as error:
        raise ValueError(f"PowerPoint 无法打开：{error}") from error

    pages: list[PageText] = []
    for slide_number, slide in enumerate(presentation.slides, start=1):
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None else None
        parts: list[str] = []
        pictures: list[tuple[bytes, str]] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                text = str(shape.text or "").strip()
                if text:
                    parts.append(text)
            if getattr(shape, "has_table", False):
                table_text = "\n".join(_table_lines(shape.table)).strip()
                if table_text:
                    parts.append(table_text)
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append((shape.image.blob, shape.image.content_type or "image/png"))

        native_content = "\n".join(parts).strip()
        extraction = "office_text"
        if len("".join(native_content.split())) < MIN_NATIVE_TEXT_CHARS and pictures and ocr is not None:
            ocr_parts = [
                ocr.extract_image(image, mime_type, source=f"{path.name} 第 {slide_number} 页图片 {index}")
                for index, (image, mime_type) in enumerate(pictures, start=1)
            ]
            parts.extend(ocr_parts)
            extraction = "office_text+ocr" if native_content else "ocr"
        content = "\n".join(parts).strip()
        if content:
            pages.append(
                PageText(
                    content=content,
                    page_number=slide_number,
                    section_title=title,
                    metadata={"source_type": "pptx", "extraction": extraction},
                )
            )
    if not pages:
        message = "PowerPoint 中没有可索引的文字"
        if ocr is None:
            message += "；如果内容都是图片，请先配置 OCR 接口"
        raise ValueError(message)
    return pages


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _load_spreadsheet(path: Path, _ocr: OCRProvider | None) -> list[PageText]:
    try:
        from openpyxl import load_workbook

        workbook = load_workbook(filename=path, read_only=True, data_only=True)
    except Exception as error:
        raise ValueError(f"Excel 文件无法打开：{error}") from error
    pages: list[PageText] = []
    try:
        for worksheet in workbook.worksheets:
            lines: list[str] = []
            for row in worksheet.iter_rows(values_only=True):
                cells = [_cell_text(value) for value in row]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    lines.append(" | ".join(cells))
            content = "\n".join(lines).strip()
            if content:
                pages.append(
                    PageText(
                        content=content,
                        section_title=f"工作表：{worksheet.title}",
                        metadata={"source_type": "spreadsheet", "extraction": "cells"},
                    )
                )
    finally:
        workbook.close()
    if not pages:
        raise ValueError("Excel 文件中没有可索引的单元格内容")
    return pages


def _load_delimited(path: Path, _ocr: OCRProvider | None) -> list[PageText]:
    content = _read_text(path)
    try:
        if path.suffix.lower() == ".tsv":
            reader = csv.reader(StringIO(content), delimiter="\t")
        else:
            try:
                dialect = csv.Sniffer().sniff(content[:4096], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            reader = csv.reader(StringIO(content), dialect=dialect)
        lines = []
        for row in reader:
            cells = [" ".join(cell.split()) for cell in row]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                lines.append(" | ".join(cells))
    except csv.Error as error:
        raise ValueError(f"表格文本无法解析：{error}") from error
    text = "\n".join(lines).strip()
    if not text:
        raise ValueError("表格文本中没有可索引的内容")
    return [
        PageText(
            content=text,
            section_title="表格数据",
            metadata={"source_type": path.suffix.lower().lstrip("."), "extraction": "rows"},
        )
    ]


def _load_image(path: Path, ocr: OCRProvider | None) -> list[PageText]:
    if ocr is None:
        raise ValueError("图片资料需要先在设置中配置 OCR API Base URL 和模型名称")
    suffix = path.suffix.lower()
    text = ocr.extract_image(
        path.read_bytes(),
        IMAGE_MIME_TYPES.get(suffix, "image/png"),
        source=path.name,
    ).strip()
    return [
        PageText(
            content=text,
            section_title="图片 OCR",
            metadata={"source_type": "image", "extraction": "ocr"},
        )
    ]


Loader = Callable[[Path, OCRProvider | None], list[PageText]]
LOADERS: dict[str, Loader] = {
    **{extension: _load_pdf for extension in PDF_EXTENSIONS},
    **{extension: _load_text for extension in MARKDOWN_EXTENSIONS | TEXT_EXTENSIONS},
    **{extension: _load_docx for extension in WORD_EXTENSIONS},
    **{extension: _load_pptx for extension in PRESENTATION_EXTENSIONS},
    **{extension: _load_spreadsheet for extension in SPREADSHEET_EXTENSIONS},
    **{extension: _load_delimited for extension in TABULAR_TEXT_EXTENSIONS},
    **{extension: _load_image for extension in IMAGE_EXTENSIONS},
}


def load_document(path: str | Path, *, ocr: OCRProvider | None = None) -> list[PageText]:
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    loader = LOADERS.get(suffix)
    if loader is None:
        raise ValueError(f"不支持的文件类型：{suffix or '无扩展名'}")
    return loader(file_path, ocr)
