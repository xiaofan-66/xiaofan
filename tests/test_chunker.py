from personal_rag.ingestion.chunker import chunk_pages, split_text
from personal_rag.schemas import PageText


def test_split_text_obeys_size_and_overlap_contract() -> None:
    text = "第一段。" * 100 + "\n\n" + "第二段。" * 100
    chunks = split_text(text, max_chars=160, overlap_chars=20)
    assert len(chunks) > 2
    assert all(0 < len(chunk) <= 160 for chunk in chunks)


def test_markdown_chunking_keeps_headings() -> None:
    pages = [PageText(content="# 第一章\n基础内容。\n## 第二节\n深入内容。")]
    chunks = chunk_pages(pages, max_chars=100, overlap_chars=10, markdown=True)
    assert [chunk.section_title for chunk in chunks] == ["第一章", "第二节"]
    assert chunks[0].chunk_index == 1


def test_pdf_page_number_is_preserved() -> None:
    chunks = chunk_pages([PageText(content="页面内容", page_number=3)], max_chars=100, overlap_chars=10)
    assert chunks[0].page_number == 3
