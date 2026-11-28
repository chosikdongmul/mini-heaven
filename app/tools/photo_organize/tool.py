"""사진 날짜별 정리(app/core/organize.py). 복사는 새 폴더에, 옮기기는 같은 폴더 안에(되돌리기 가능)."""

from __future__ import annotations

from pathlib import Path

from app.core import organize
from app.core.jobs import ToolError


def run(ctx, inputs, options):
    folder = Path(inputs[0])
    if not folder.is_dir():
        raise ToolError("need_folder")
    if not organize.plan(folder, options):
        raise ToolError("no_photos", "", name=folder.name)
    try:
        done = organize.apply(folder, options, lambda f: ctx.progress(f))
    except OSError as exc:
        raise ToolError("rename_failed", str(exc)) from exc
    ctx.add_result(done)
