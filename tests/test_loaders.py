from pathlib import Path

from docx import Document
from openpyxl import Workbook
import pymupdf
import pytest
from pptx import Presentation

from personal_rag.ingestion.loaders import SUPPORTED_EXTENSIONS, load_document


class FakeOCR:
    version = "fake-ocr"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int]] = []

    def extract_image(self, content: bytes, mime_type: str, *, source: str = "") -> str:
        self.calls.append((mime_type, source, len(content)))
        return f"OCR 识别内容：{source}"


def test_supported_extensions_cover_common_study_files() -> None:
    assert {".pdf", ".docx", ".pptx", ".xlsx", ".md", ".txt", ".csv", ".png"}.issubset(
        SUPPORTED_EXTENSIONS
    )


def test_docx_loader_keeps_headings_paragraphs_and_tables(tmp_path: Path) -> None:
    path = tmp_path / "notes.docx"
    document = Document()
    document.add_heading("第一章", level=1)
    document.add_paragraph("这是 Word 正文内容。")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "名称"
    table.cell(0, 1).text = "说明"
    table.cell(1, 0).text = "RAG"
    table.cell(1, 1).text = "资料检索"
    document.save(path)

    pages = load_document(path)

    assert pages[0].section_title == "第一章"
    assert "这是 Word 正文内容" in pages[0].content
    assert "RAG | 资料检索" in pages[0].content
    assert pages[0].metadata["source_type"] == "docx"


def test_pptx_loader_keeps_slide_number_and_title(tmp_path: Path) -> None:
    path = tmp_path / "slides.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "课程重点"
    slide.placeholders[1].text = "第一条内容\n第二条内容"
    presentation.save(path)

    pages = load_document(path)

    assert pages[0].page_number == 1
    assert pages[0].section_title == "课程重点"
    assert "第二条内容" in pages[0].content
    assert pages[0].metadata["source_type"] == "pptx"


def test_xlsx_loader_keeps_sheet_name_and_rows(tmp_path: Path) -> None:
    path = tmp_path / "table.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "成绩"
    worksheet.append(["姓名", "分数"])
    worksheet.append(["小明", 95])
    workbook.save(path)

    pages = load_document(path)

    assert pages[0].section_title == "工作表：成绩"
    assert "姓名 | 分数" in pages[0].content
    assert "小明 | 95" in pages[0].content


def test_csv_loader_preserves_rows(tmp_path: Path) -> None:
    path = tmp_path / "terms.csv"
    path.write_text("术语,解释\nRAG,先检索再回答\n", encoding="utf-8")

    pages = load_document(path)

    assert pages[0].section_title == "表格数据"
    assert "RAG | 先检索再回答" in pages[0].content


def test_image_requires_ocr_and_uses_configured_provider(tmp_path: Path) -> None:
    path = tmp_path / "scan.png"
    path.write_bytes(b"fake-image-content")

    with pytest.raises(ValueError, match="配置 OCR"):
        load_document(path)

    ocr = FakeOCR()
    pages = load_document(path, ocr=ocr)
    assert pages[0].content == "OCR 识别内容：scan.png"
    assert pages[0].metadata["extraction"] == "ocr"
    assert ocr.calls[0][0] == "image/png"


def test_blank_pdf_uses_ocr_page_by_page(tmp_path: Path) -> None:
    path = tmp_path / "scan.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(path)
    document.close()

    ocr = FakeOCR()
    pages = load_document(path, ocr=ocr)

    assert pages[0].page_number == 1
    assert pages[0].metadata["extraction"] == "ocr"
    assert "第 1 页" in pages[0].content
    assert ocr.calls[0][0] == "image/png"
    assert ocr.calls[0][2] > 0


def test_text_pdf_does_not_call_ocr(tmp_path: Path) -> None:
    path = tmp_path / "text.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "This PDF already contains enough readable native text for indexing.")
    document.save(path)
    document.close()

    ocr = FakeOCR()
    pages = load_document(path, ocr=ocr)

    assert pages[0].metadata["extraction"] == "text"
    assert ocr.calls == []
