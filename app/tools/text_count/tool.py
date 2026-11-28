"""글자 수 세기: 화면에서 바로 센다(실행 버튼 없음). 여기서는 넣은 TXT 파일 읽기만 한다(인코딩 자동, core/textenc)."""

from __future__ import annotations

from pathlib import Path

from app.core import textenc
from app.core.jobs import ToolError


def read_text(path: str | Path) -> str:
    with open(path, "rb") as f:
        data = f.read(5_000_000)
    try:
        return textenc.read(data).text
    except textenc.UnknownEncoding:
        return data.decode("utf-8", "replace")


def run(ctx, inputs, options):
    raise ToolError("nothing_to_do")
