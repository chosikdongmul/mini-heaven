"""이름 일괄 변경. 새 파일을 만들지 않고 이름만 바꾸며, 마지막 작업은 되돌릴 수 있다(app/core/rename.py)."""

from __future__ import annotations

from app.core import rename
from app.core.jobs import ToolError


def run(ctx, inputs, options):
    if options.get("mode") == "replace" and not (options.get("find") or ""):
        raise ToolError("no_find")
    if not any(s["changed"] for s in rename.plan(inputs, options)):
        raise ToolError("nothing_to_rename")
    ctx.progress(0.3)
    try:
        renamed = rename.apply(inputs, options)
    except OSError as exc:
        raise ToolError("rename_failed", str(exc)) from exc
    ctx.add_result(renamed)
