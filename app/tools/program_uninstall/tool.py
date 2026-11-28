"""프로그램 강제 제거: 화면에서 목록·찾기·지우기를 바로 한다(api.uninstall_*, core/uninstall). 실행 버튼은 없다."""

from __future__ import annotations

from app.core.jobs import ToolError


def run(ctx, inputs, options):
    raise ToolError("nothing_to_do")
