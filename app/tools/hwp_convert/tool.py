"""한글 변환: 한컴오피스가 있으면 한글 프로그램이(고품질 모드), 없으면 오픈소스가(기본 모드) 바꾼다."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.core import hwp, office
from app.core.jobs import ToolError


def needed_engines(options: dict) -> list[str]:
    """화면이 '먼저 받을 엔진'을 물을 때 쓴다. 한컴이 있으면 아무것도 필요 없다."""
    if hwp.mode() == "hancom":
        # 한글 버전에 따라 자동화로 Word 저장이 안 될 수 있어서, DOCX는 기본 모드로 이어 바꿀 준비를 해 둔다
        return ["java", "libreoffice", "h2orestart"] if options.get("target") == "docx" else []
    if options.get("target", "pdf") in ("hwpx", "txt"):
        return ["java"]
    return ["java", "libreoffice", "h2orestart"]


def run(ctx, inputs, options):
    src = Path(inputs[0])
    target = options.get("target", "pdf")
    info = hwp.inspect(src)
    if info["password"]:
        raise ToolError("encrypted", "", name=src.name)
    if info["kind"] == target:
        raise ToolError("same_format", "", name=src.name)

    out = ctx.new_output(src, ext="." + target)
    if hwp.mode() == "hancom":
        ctx.progress(0.1, "hwp_hancom")
        try:
            hwp.hancom_convert(src, out, target)
            return
        except ToolError:
            if target != "docx":
                raise
        # 이 한글은 Word로 저장하지 못한다 → 기본 모드로 이어서
        out.unlink(missing_ok=True)
        ctx.note("hwp_docx_basic")

    ctx.progress(0.05, "hwp_basic")
    if target == "hwpx":
        hwp.java_tool(ctx, "hwpx", src, out)
    elif target == "txt":
        hwp.java_tool(ctx, "text", src, out)
    else:
        with tempfile.TemporaryDirectory(prefix="mh-hwp-") as tmp:
            produced = office.convert(ctx, src, Path(tmp), target)
            produced.replace(out)
