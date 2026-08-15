"""Page-aware, heading-aware text chunking."""

from __future__ import annotations

import re
from typing import Iterable

from personal_rag.schemas import PageText, PreparedChunk


MARKDOWN_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$")


def _markdown_sections(content: str, inherited_title: str | None = None) -> list[tuple[str | None, str]]:
    sections: list[tuple[str | None, str]] = []
    current_title = inherited_title
    buffer: list[str] = []
    for line in content.splitlines():
        match = MARKDOWN_HEADING.match(line)
        if match:
            text = "\n".join(buffer).strip()
            if text:
                sections.append((current_title, text))
            current_title = match.group(1).strip()
            buffer = []
        else:
            buffer.append(line)
    text = "\n".join(buffer).strip()
    if text:
        sections.append((current_title, text))
    return sections or [(inherited_title, content.strip())]


def split_text(text: str, max_chars: int = 900, overlap_chars: int = 120) -> list[str]:
    if max_chars <= 0:
        raise ValueError("max_chars 必须大于 0")
    if overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("overlap_chars 必须小于 max_chars")
    normalized = "\n".join(line.rstrip() for line in text.strip().splitlines()).strip()
    if not normalized:
        return []
    if len(normalized) <= max_chars:
        return [normalized]

    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        hard_end = min(len(normalized), start + max_chars)
        end = hard_end
        if hard_end < len(normalized):
            lower_bound = start + max_chars // 2
            candidates = [
                normalized.rfind("\n\n", lower_bound, hard_end),
                normalized.rfind("\n", lower_bound, hard_end),
                normalized.rfind("。", lower_bound, hard_end),
                normalized.rfind("；", lower_bound, hard_end),
            ]
            boundary = max(candidates)
            if boundary > start:
                end = boundary + 1
        piece = normalized[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(normalized):
            break
        next_start = max(end - overlap_chars, start + 1)
        start = next_start
    return chunks


def chunk_pages(
    pages: Iterable[PageText],
    *,
    max_chars: int = 900,
    overlap_chars: int = 120,
    markdown: bool = False,
) -> list[PreparedChunk]:
    chunks: list[PreparedChunk] = []
    for page in pages:
        sections = _markdown_sections(page.content, page.section_title) if markdown else [(page.section_title, page.content)]
        for section_title, section_text in sections:
            for piece in split_text(section_text, max_chars=max_chars, overlap_chars=overlap_chars):
                chunks.append(
                    PreparedChunk(
                        content=piece,
                        page_number=page.page_number,
                        section_title=section_title,
                        chunk_index=len(chunks) + 1,
                        metadata=dict(page.metadata),
                    )
                )
    return chunks
