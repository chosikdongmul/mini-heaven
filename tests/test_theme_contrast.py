"""모든 색 테마 × 밝기 × 강조색 조합에서 글자와 배경의 대비가 4.5:1 이상인지."""

import importlib.util
import itertools
from pathlib import Path

import pytest

from app.core import assets
from app.core.settings import ACCENT_CHOICES, ACCENTS

ROOT = Path(__file__).resolve().parents[1]

MIN_RATIO = 4.5

TEXTS = ["text", "textMuted", "accentText", "success", "warning", "danger"]
SURFACES = ["bg", "sidebar", "card", "cardHover", "field", "accentSoft"]
# 상태 배지: 색 글자 + 같은 색 옅은 배경, 그리고 그 위의 본문 글자
STATUS = [(c, f"{c}Soft") for c in ("success", "warning", "danger")]


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def palette(mode: str, accent: str) -> dict[str, str]:
    t = assets.themes()
    return {**t[mode]["color"], **t["accents"][accent][mode]}


def pairs(colors):
    for fg, bg in itertools.product(TEXTS, SURFACES):
        yield fg, bg
    for fg, bg in STATUS:
        yield fg, bg
        yield "text", bg
    yield "onAccent", "accent"
    yield "paperText", "paper"  # 서명 칸(밝기와 상관없이 흰 종이)
    for bg in ("diffAdd", "diffDel"):  # 파일 비교의 바뀐 줄(줄 번호·위치는 흐린 글자)
        yield "text", bg
        yield "textMuted", bg
    for bg in ("diffAddStrong", "diffDelStrong"):  # 줄 안에서 바뀐 글자(보통 글자만 올라감)
        yield "text", bg


def test_accent_list_matches_settings():
    assert set(assets.themes()["accents"]) == set(ACCENTS)


@pytest.mark.parametrize("mode,accent", list(itertools.product(["light", "dark"], ACCENTS)))
def test_contrast(mode, accent):
    colors = palette(mode, accent)
    failures = [
        f"{fg} on {bg}: {contrast(colors[fg], colors[bg]):.2f}"
        for fg, bg in pairs(colors)
        if contrast(colors[fg], colors[bg]) < MIN_RATIO
    ]
    assert not failures, failures


PALETTES = assets.themes()["palettes"]


def _make_themes():
    spec = importlib.util.spec_from_file_location("make_themes", ROOT / "scripts" / "make_themes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_palettes_file_is_up_to_date():
    """themes/palettes.json 은 scripts/make_themes.py 결과 그대로(기본 테마·강조색을 고치면 다시 만들 것)."""
    assert (ROOT / "themes" / "palettes.json").read_text(encoding="utf-8") == _make_themes().render()


def test_default_palette_is_the_classic_theme():
    t = assets.themes()
    default = PALETTES[0]
    assert default["id"] == "default"
    for mode in ("light", "dark"):
        assert default[mode]["color"] == t[mode]["color"]
        assert default[mode]["accents"]["theme"] == t["accents"]["sky"][mode]
        for accent in ACCENTS:
            assert default[mode]["accents"][accent] == t["accents"][accent][mode]


def test_every_palette_has_both_modes_and_all_accents():
    ids = [p["id"] for p in PALETTES]
    assert len(ids) == len(set(ids)) >= 10
    keys = set(PALETTES[0]["light"]["color"])
    for p in PALETTES:
        assert p["label"] and p["desc"]
        for mode in ("light", "dark"):
            assert set(p[mode]["color"]) == keys, p["id"]
            assert set(p[mode]["accents"]) == set(ACCENT_CHOICES), p["id"]


@pytest.mark.parametrize(
    "pid,mode,accent",
    [(p["id"], m, a) for p in PALETTES for m in ("light", "dark") for a in ACCENT_CHOICES],
)
def test_palette_contrast(pid, mode, accent):
    p = next(x for x in PALETTES if x["id"] == pid)
    colors = {**p[mode]["color"], **p[mode]["accents"][accent]}
    failures = [
        f"{fg} on {bg}: {contrast(colors[fg], colors[bg]):.2f}"
        for fg, bg in pairs(colors)
        if contrast(colors[fg], colors[bg]) < MIN_RATIO
    ]
    assert not failures, failures


def test_font_packs_are_bundled_with_licenses():
    fonts = assets.themes()["fonts"]
    assert fonts[0]["id"] == "pretendard"
    licenses = (ROOT / "ui" / "fonts" / "LICENSES.md").read_text(encoding="utf-8")
    assert (ROOT / "ui" / "fonts" / "OFL.txt").is_file()
    main = (ROOT / "ui" / "src" / "main.tsx").read_text(encoding="utf-8")
    for font in fonts:
        assert font["label"] and font["desc"] and font["family"] and font["num"] and font["mono"]
        assert f"`{font['id']}`" in licenses, font["id"]
        if font["id"] == "pretendard":
            continue
        css = ROOT / "ui" / "fonts" / font["id"] / "font.css"
        assert css.is_file(), css
        assert "http" not in css.read_text(encoding="utf-8")  # 인터넷 없이
        assert f"../fonts/{font['id']}/font.css" in main, font["id"]
