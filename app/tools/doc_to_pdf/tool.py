"""문서 → PDF: LibreOffice(헤드리스)로 바꾼다. HWPX는 H2Orestart 확장이 읽는다."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.core import office
from app.core.jobs import ToolError


def run(ctx, inputs, options):
    src = Path(inputs[0])
    if office.is_encrypted(src):
        raise ToolError("encrypted", "", name=src.name)
    ctx.progress(0.05, "office_converting")
    out = ctx.new_output(src, ext=".pdf")
    with tempfile.TemporaryDirectory(prefix="mh-office-") as tmp:
        produced = office.convert(ctx, src, Path(tmp), "pdf")
        produced.replace(out)
