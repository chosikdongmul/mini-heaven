"""사진 날짜별 정리: 계획(미리보기와 실행이 같은 계산), 복사/옮기기, 옮기기 되돌리기.

찍은 날(EXIF)이 없으면 수정한 날을 쓴다. 이미 같은 이름이 있으면 ' (2)'처럼 번호를 붙인다.
- 복사: '<폴더 이름>_날짜별' 새 폴더에 복사(원본은 그대로)
- 옮기기: 같은 폴더 안에 연·월 폴더를 만들어 옮기고, 되돌리기 기록을 남긴다
"""

from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import images, paths

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".dng", ".cr2", ".nef", ".arw"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".3gp", ".mts"}


def _journal() -> Path:
    return paths.data_dir() / "undo" / "organize.json"


def _date(path: Path) -> datetime:
    if path.suffix.lower() in PHOTO_EXTS - {".dng", ".cr2", ".nef", ".arw"}:
        taken = images.taken_date(path)
        if taken:
            return taken
    return datetime.fromtimestamp(path.stat().st_mtime)


def _subdir(d: datetime, layout: str) -> Path:
    if layout == "year":
        return Path(f"{d:%Y}")
    if layout == "month":
        return Path(f"{d:%Y-%m}")
    return Path(f"{d:%Y}") / f"{d:%Y-%m}"


def target_root(folder: Path, action: str) -> Path:
    return folder if action == "move" else folder.with_name(folder.name + "_날짜별")


def plan(folder: Path, options: dict[str, Any]) -> list[dict[str, str]]:
    """[{src, dst}] — 폴더 바로 아래의 사진(·영상)만. 이미 연·월 폴더 안에 있는 것은 건드리지 않는다."""
    exts = PHOTO_EXTS | (VIDEO_EXTS if options.get("videos", True) else set())
    action = options.get("action", "copy")
    root = target_root(folder, action)
    taken: set[Path] = set()
    result = []
    for src in sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts):
        dst = root / _subdir(_date(src), options.get("layout", "year_month")) / src.name
        n = 2
        while dst in taken or dst.exists():
            dst = dst.with_name(f"{src.stem} ({n}){src.suffix}")
            n += 1
        taken.add(dst)
        result.append({"src": str(src), "dst": str(dst)})
    return result


def summary(steps: list[dict[str, str]], folder: Path, action: str) -> list[dict[str, Any]]:
    """미리보기용: 폴더별 개수."""
    root = target_root(folder, action)
    counts: dict[str, int] = {}
    for s in steps:
        key = str(Path(s["dst"]).parent.relative_to(root)).replace("\\", " / ")
        counts[key] = counts.get(key, 0) + 1
    return [{"folder": k, "count": v} for k, v in sorted(counts.items())]


def apply(folder: Path, options: dict[str, Any], progress=None) -> list[str]:
    steps = plan(folder, options)
    move = options.get("action") == "move"
    done: list[tuple[str, str]] = []
    try:
        for n, s in enumerate(steps):
            dst = Path(s["dst"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            if move:
                os.rename(s["src"], dst)
            else:
                shutil.copy2(s["src"], dst)
            done.append((s["src"], s["dst"]))
            if progress:
                progress((n + 1) / len(steps))
    except OSError:
        if move:  # 옮기다 실패하면 옮긴 것을 모두 원래대로
            for src, dst in reversed(done):
                try:
                    os.rename(dst, src)
                except OSError:
                    pass
        raise
    if move:
        j = _journal()
        j.parent.mkdir(parents=True, exist_ok=True)
        j.write_text(json.dumps({"time": time.time(), "items": done}, ensure_ascii=False), encoding="utf-8")
    return [d for _, d in done]


def undo() -> dict[str, Any]:
    """마지막 '옮기기'를 되돌리고, 비게 된 연·월 폴더는 지운다."""
    try:
        record = json.loads(_journal().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "code": "nothing", "restored": 0, "skipped": 0}
    restored = skipped = 0
    parents: set[Path] = set()
    for src, dst in reversed(record["items"]):
        s, d = Path(src), Path(dst)
        if d.exists() and not s.exists():
            os.rename(d, s)
            restored += 1
            parents.update([d.parent, d.parent.parent])
        else:
            skipped += 1
    for folder in sorted(parents, key=lambda p: len(p.parts), reverse=True):
        try:
            folder.rmdir()  # 빈 폴더만 지워진다
        except OSError:
            pass
    _journal().unlink(missing_ok=True)
    return {"ok": True, "restored": restored, "skipped": skipped}

