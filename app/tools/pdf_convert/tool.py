"""PDF → DOCX(pdf2docx) / JPG·PNG / TXT(PyMuPDF)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from app.core import pdf


class _Progress(logging.Handler):
    """pdf2docx 가 남기는 "(3/10) Page 3" 같은 기록으로 진행률을 낸다."""

    def __init__(self, ctx) -> None:
        super().__init__(logging.INFO)
        self.ctx = ctx
        self.phase = 0.0

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if "[4/4]" in message:  # 분석(앞 절반)이 끝나고 문서 만들기(뒤 절반)
            self.phase = 0.5
        m = re.search(r"\((\d+)/(\d+)\)", message)
        if m and not self.ctx.cancelled:
            done, total = int(m.group(1)), int(m.group(2))
            self.ctx.progress(min(0.99, self.phase + 0.5 * done / max(total, 1)))


def _to_docx(ctx, src: Path, pages: list[int]) -> None:
    from pdf2docx import Converter

    out = ctx.new_output(src, ext=".docx")
    handler = _Progress(ctx)
    log = logging.getLogger()
    log.addHandler(handler)
    old = log.level
    log.setLevel(logging.INFO)
    try:
        cv = Converter(str(src))
        try:
            # pdf2docx는 중간에 멈출 수 없어서, 취소하면 끝난 뒤 결과를 버린다
            cv.convert(str(out), pages=pages)
        finally:
            cv.close()
    finally:
        log.removeHandler(handler)
        log.setLevel(old)


def run(ctx, inputs, options):
    src = Path(inputs[0])
    target = options.get("target", "docx")
    with pdf.open_pdf(src) as doc:
        pages = pdf.pages_of(options.get("pages", ""), doc.page_count)
        if target == "docx":
            pass  # 아래에서 pdf2docx가 다시 연다
        elif target == "txt":
            out = ctx.new_output(src, ext=".txt")
            with open(out, "w", encoding="utf-8-sig") as fh:  # 메모장에서 한글이 깨지지 않게 BOM
                for n, i in enumerate(pages):
                    ctx.progress(n / len(pages))
                    if n:
                        fh.write("\n\f\n")
                    fh.write(doc[i].get_text())
            return
        else:
            dpi = int(options.get("dpi") or 150)
            for n, i in enumerate(pages):
                ctx.progress(n / len(pages))
                pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
                out = ctx.new_output(src, ext="." + target, task=f"{i + 1}쪽")
                if target == "jpg":
                    out.write_bytes(pix.tobytes("jpeg", jpg_quality=90))
                else:
                    pix.save(out)
            return
    _to_docx(ctx, src, pages)
