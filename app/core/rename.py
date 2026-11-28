"""이름 일괄 변경: 새 이름 계산(미리보기와 실행이 같은 함수), 안전하게 바꾸기, 마지막 작업 되돌리기.

파일 내용은 건드리지 않고 이름만 바꾼다. 같은 폴더 안에서만 바꾸고, 이미 있는 이름은 번호를 붙여 피한다.
a→b, b→a 처럼 서로 바뀌는 경우를 위해 먼저 임시 이름으로 옮긴 뒤 최종 이름으로 옮긴다.
도중에 실패하면 바꾼 것을 모두 원래대로 돌린다.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import files, images, paths

DATE_FORMATS = {"dash": "%Y-%m-%d", "compact": "%Y%m%d", "korean": "%Y년 %m월 %d일"}


def _journal() -> Path:
    return paths.data_dir() / "undo" / "rename.json"


def _date_of(path: Path, source: str) -> datetime:
    if source == "taken":
        taken = images.taken_date(path) if files.mime_of(path).startswith("image/") else None
        if taken:
            return taken
    return datetime.fromtimestamp(path.stat().st_mtime)


def new_stem(path: Path, index: int, count: int, options: dict[str, Any]) -> str:
    mode = options.get("mode", "number")
    stem = path.stem
    if mode == "number":
        start = int(options.get("start", 1))
        n = start + index
        digits = options.get("digits", "auto")
        width = max(2, len(str(start + count - 1))) if digits == "auto" else int(digits)
        number = str(n).zfill(width)
        base = (options.get("name") or "").strip()
        return f"{base}_{number}" if base else f"{stem}_{number}"
    if mode == "date":
        date = _date_of(path, options.get("date_source", "taken")).strftime(DATE_FORMATS[options.get("date_format", "dash")])
        return f"{date}_{stem}" if options.get("position", "front") == "front" else f"{stem}_{date}"
    find = options.get("find") or ""
    return stem.replace(find, options.get("replace") or "") if find else stem


def plan(items: list[str], options: dict[str, Any]) -> list[dict[str, Any]]:
    """[{old, new, changed}] — 같은 이름이 겹치면 ' (2)'처럼 번호를 붙인다."""
    sources = [Path(p) for p in items]
    moving = {p.resolve() for p in sources}
    taken: set[Path] = set()
    result = []
    for i, src in enumerate(sources):
        stem = files.safe_part(new_stem(src, i, len(sources), options))
        target = src.with_name(stem + src.suffix)
        n = 2
        # 다른 파일이 이미 쓰는 이름(이번에 함께 바뀌는 파일은 제외)이나 이번에 먼저 정한 이름은 피한다
        while target.resolve() in taken or (target.exists() and target.resolve() not in moving):
            target = src.with_name(f"{stem} ({n}){src.suffix}")
            n += 1
        taken.add(target.resolve())
        result.append({"old": str(src), "new": str(target), "changed": target.resolve() != src.resolve()})
    return result


def apply(items: list[str], options: dict[str, Any]) -> list[str]:
    steps = [s for s in plan(items, options) if s["changed"]]
    done: list[tuple[Path, Path]] = []  # (지금 이름, 원래 이름)
    try:
        temps = []
        for s in steps:
            old = Path(s["old"])
            tmp = old.with_name(f".mh-rename-{uuid.uuid4().hex[:8]}{old.suffix}")
            os.rename(old, tmp)
            done.append((tmp, old))
            temps.append((tmp, Path(s["new"]), old))
        for tmp, new, old in temps:
            if new.exists():
                raise FileExistsError(str(new))
            os.rename(tmp, new)
            done[done.index((tmp, old))] = (new, old)
    except OSError:
        for now, original in reversed(done):  # 하나라도 실패하면 모두 원래대로
            try:
                os.rename(now, original)
            except OSError:
                pass
        raise
    journal = _journal()
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps({"time": time.time(), "items": [[str(n), str(o)] for n, o in done]},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    return [str(n) for n, _ in done]


def last() -> dict[str, Any] | None:
    try:
        return json.loads(_journal().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def undo() -> dict[str, Any]:
    """마지막 이름 바꾸기를 되돌린다. 그사이 옮겨졌거나 원래 이름이 생긴 파일은 건너뛴다."""
    record = last()
    if not record:
        return {"ok": False, "code": "nothing", "restored": 0, "skipped": 0}
    restored = skipped = 0
    for now, original in reversed(record["items"]):
        now_p, orig_p = Path(now), Path(original)
        if now_p.exists() and not orig_p.exists():
            os.rename(now_p, orig_p)
            restored += 1
        else:
            skipped += 1
    _journal().unlink(missing_ok=True)
    return {"ok": True, "restored": restored, "skipped": skipped}
