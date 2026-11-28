"""PDF 도우미(PyMuPDF): 열기(암호 확인), 쪽 범위 읽기, 썸네일."""

from __future__ import annotations

import base64
import re
from pathlib import Path

import pymupdf

from .jobs import ToolError

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


def open_pdf(path: str | Path) -> pymupdf.Document:
    """열 수 없거나 암호가 걸렸으면 이유를 담은 ToolError."""
    p = Path(path)
    try:
        doc = pymupdf.open(p)
    except Exception as exc:  # 손상된 파일
        raise ToolError("not_pdf", str(exc), name=p.name) from exc
    if not doc.is_pdf:
        doc.close()
        raise ToolError("not_pdf", "", name=p.name)
    if doc.needs_pass:
        doc.close()
        raise ToolError("encrypted", "", name=p.name)
    return doc


def parse_ranges(text: str, count: int) -> list[list[int]]:
    """"1-3, 5, 7-" → [[0,1,2],[4],[6,…,count-1]] (0부터 세는 쪽 번호 묶음). 비어 있으면 전체 한 묶음."""
    text = (text or "").strip()
    if not text:
        return [list(range(count))]
    groups = []
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)\s*[-~]\s*(\d*)|(\d+)", part)
        if not m:
            raise ToolError("bad_range", "", text=text)
        if m.group(3):
            start = end = int(m.group(3))
        else:
            start = int(m.group(1) or 1)
            end = int(m.group(2) or count)
        if start < 1 or end < start or start > count:
            raise ToolError("bad_range", "", text=text)
        groups.append(list(range(start - 1, min(end, count))))
    if not groups:
        raise ToolError("bad_range", "", text=text)
    return groups


def pages_of(text: str, count: int) -> list[int]:
    """쪽 범위를 한 줄로(겹치면 한 번만, 적은 순서대로)."""
    seen, result = set(), []
    for group in parse_ranges(text, count):
        for i in group:
            if i not in seen:
                seen.add(i)
                result.append(i)
    return result


def thumbnails(path: str | Path, width: int = 150, limit: int = 400) -> dict:
    """쪽마다 작은 그림(JPEG data URL). 암호가 걸렸으면 {"error": "encrypted"}."""
    try:
        doc = open_pdf(path)
    except ToolError as exc:
        return {"error": exc.code, "count": 0, "pages": []}
    with doc:
        pages = []
        for page in doc.pages(0, min(doc.page_count, limit)):
            zoom = width / max(page.rect.width, 1)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            pages.append("data:image/jpeg;base64," + base64.b64encode(pix.tobytes("jpeg", jpg_quality=70)).decode("ascii"))
        return {"count": doc.page_count, "pages": pages}


def page_image(path: str | Path, which: str | int = 0, width: int = 560) -> dict | None:
    """쪽 그림(PNG data URL)과 쪽 크기. which: 쪽 번호(0부터), "first", "last"."""
    try:
        doc = open_pdf(path)
    except ToolError:
        return None
    with doc:
        if not doc.page_count:
            return None
        index = doc.page_count - 1 if which == "last" else 0 if which == "first" else max(0, min(int(which), doc.page_count - 1))
        page = doc[index]
        zoom = width / max(page.rect.width, 1)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return {"src": "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii"),
                "width": page.rect.width, "height": page.rect.height, "index": index, "count": doc.page_count}


def first_page_image(path: str | Path, width: int = 480) -> str | None:
    try:
        doc = open_pdf(path)
    except ToolError:
        return None
    with doc:
        if not doc.page_count:
            return None
        page = doc[0]
        zoom = width / max(page.rect.width, 1)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")
