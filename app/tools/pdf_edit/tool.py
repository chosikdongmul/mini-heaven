"""PDF 편집: 넣은 PDF들의 쪽을 고른 순서·회전대로 모아서 한 파일 / 한 쪽씩 / 범위별로 저장한다.

pages 옵션: [{"file": 넣은 파일 번호, "page": 0부터 쪽 번호, "rotate": 0|90|180|270}, ...]
비어 있으면 넣은 순서대로 모든 쪽(= 합치기).
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.core import pdf
from app.core.jobs import ToolError


def _plan(docs, pages):
    if not pages:
        return [(f, p, 0) for f, doc in enumerate(docs) for p in range(doc.page_count)]
    plan = []
    for item in pages:
        f, p, r = item["file"], item["page"], item.get("rotate", 0) % 360
        if not (0 <= f < len(docs) and 0 <= p < docs[f].page_count):
            continue
        plan.append((f, p, r))
    return plan


def _build(docs, plan) -> pymupdf.Document:
    out = pymupdf.open()
    for f, p, r in plan:
        out.insert_pdf(docs[f], from_page=p, to_page=p)
        if r:
            page = out[-1]
            page.set_rotation((page.rotation + r) % 360)
    return out


def _save(doc: pymupdf.Document, path: Path) -> None:
    doc.save(path, garbage=3, deflate=True)


def run(ctx, inputs, options):
    sources = [Path(p) for p in inputs]
    docs = [pdf.open_pdf(p) for p in sources]
    try:
        plan = _plan(docs, options.get("pages") or [])
        if not plan:
            raise ToolError("no_pages")
        ctx.progress(0.1)
        edited = _build(docs, plan)
        first = sources[0]
        mode = options.get("output", "one")
        if mode == "one":
            task = "합치기" if len(sources) > 1 and not options.get("pages") else None
            _save(edited, ctx.new_output(first, ext=".pdf", task=task))
        else:
            groups = [[i] for i in range(edited.page_count)] if mode == "each" else pdf.parse_ranges(options.get("ranges", ""), edited.page_count)
            for n, group in enumerate(groups):
                ctx.progress(0.1 + 0.9 * n / len(groups))
                part = pymupdf.open()
                for i in group:
                    part.insert_pdf(edited, from_page=i, to_page=i)
                label = f"{group[0] + 1}쪽" if len(group) == 1 else f"{group[0] + 1}-{group[-1] + 1}쪽"
                _save(part, ctx.new_output(first, ext=".pdf", task=label))
                part.close()
        edited.close()
    finally:
        for d in docs:
            d.close()
