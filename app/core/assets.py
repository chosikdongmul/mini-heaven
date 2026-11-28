"""테마 토큰과 캐릭터 그림 읽기."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from . import paths

CHARACTER_NAMES = ("face", "hello", "idle", "working", "done", "fail")


def themes(folder: Path | None = None) -> dict:
    """light·dark·accents: 기본 테마(앱 밖 창들도 씀). palettes: 색 테마 목록(scripts/make_themes.py 가 만듦), fonts: 글꼴 조합."""
    folder = folder or paths.THEMES_DIR
    load = lambda name: json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    return {
        "light": load("light"),
        "dark": load("dark"),
        "accents": load("accents"),
        "palettes": load("palettes")["palettes"],
        "fonts": load("fonts")["fonts"],
    }


def theme_ids(kind: str) -> tuple[str, ...]:
    """'palettes' 또는 'fonts' 의 id 목록(설정 값 확인용)."""
    try:
        return tuple(item["id"] for item in themes()[kind])
    except (OSError, ValueError, KeyError):
        return ()


def _data_url(file: Path) -> str:
    mime = "image/svg+xml" if file.suffix.lower() == ".svg" else "image/png"
    return f"data:{mime};base64,{base64.b64encode(file.read_bytes()).decode('ascii')}"


def character(name: str, folder: Path | None = None) -> dict | None:
    """SVG가 있으면 SVG, 없으면 PNG(@2x가 있으면 함께). 외주 그림을 같은 이름으로 넣으면 바로 바뀐다."""
    folder = folder or paths.CHARACTER_DIR
    svg = folder / f"{name}.svg"
    if svg.is_file():
        return {"src": _data_url(svg)}
    png, png2x = folder / f"{name}.png", folder / f"{name}@2x.png"
    if png.is_file():
        result = {"src": _data_url(png)}
        if png2x.is_file():
            result["src2x"] = _data_url(png2x)
        return result
    if png2x.is_file():
        return {"src": _data_url(png2x)}
    return None


def maker_mark() -> str | None:
    """만든 사람 마크(헌팅캡을 쓴 아저씨, Darkroom 과 같은 마크)"""
    mark = paths.BRAND_DIR / "maker.svg"
    return _data_url(mark) if mark.is_file() else None


def characters(folder: Path | None = None) -> dict:
    return {name: character(name, folder) for name in CHARACTER_NAMES}
