"""PDF 압축: 약하게는 PyMuPDF로 화질 그대로 정리, 보통·강하게는 Ghostscript로 사진 해상도를 낮춘다.

결과가 원본보다 크면 버리고 이유를 알려 준다(이미 잘 압축된 PDF).
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from app.core import files, pdf
from app.core.jobs import ToolError

GS_SETTINGS = {"medium": "/ebook", "strong": "/screen"}


def _ghostscript(ctx, src: Path, out: Path, setting: str) -> None:
    lines: list[str] = []
    # Ghostscript는 한글·이모지 경로를 잘 못 다뤄서 영문 이름 임시 파일로 넘긴다
    with tempfile.TemporaryDirectory(prefix="mh-gs-") as tmp:
        safe = Path(files.short_path(tmp))
        shutil.copy2(src, safe / "in.pdf")
        code = ctx.run_engine("ghostscript", [
            "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6", f"-dPDFSETTINGS={setting}",
            "-dNOPAUSE", "-dBATCH", "-dQUIET", "-dSAFER", "-dDetectDuplicateImages=true",
            f"-sOutputFile={safe / 'out.pdf'}", str(safe / "in.pdf"),
        ], on_line=lines.append)
        if code != 0 or not (safe / "out.pdf").is_file():
            raise ToolError("convert_failed", "\n".join(lines[-8:]), name=src.name)
        shutil.move(str(safe / "out.pdf"), str(out))


def run(ctx, inputs, options):
    src = Path(inputs[0])
    strength = options.get("strength", "medium")
    with pdf.open_pdf(src) as doc:  # 암호·손상 확인
        light = strength == "light"
        out = ctx.new_output(src, ext=".pdf")
        if light:
            doc.subset_fonts()
            doc.save(out, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)
    ctx.progress(0.2, "pdf_compressing")
    if not light:
        _ghostscript(ctx, src, out, GS_SETTINGS.get(strength, "/ebook"))
    before, after = src.stat().st_size, out.stat().st_size
    if after >= before:
        raise ToolError("no_gain", "", name=src.name)
