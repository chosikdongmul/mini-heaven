"""단위 변환: 화면에서 바로 바꾼다(실행 버튼 없음, 파일 없음). 단위 표는 ui/src/tools/unit_convert/units.ts."""

from __future__ import annotations

from app.core.jobs import ToolError


def run(ctx, inputs, options):
    raise ToolError("nothing_to_do")
