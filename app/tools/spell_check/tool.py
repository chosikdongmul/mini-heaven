"""맞춤법 교정: 화면에서 바로 고친다(실행 버튼 없음). 교정은 app/core/spellfix, 화면은 ui/src/tools/spell_check."""

from __future__ import annotations

from app.core.jobs import ToolError


def run(ctx, inputs, options):
    raise ToolError("nothing_to_do")
