"""CLAUDE.md 규칙 검사: 화면 코드에 색·글꼴·그림 경로를 직접 쓰지 않고, 문구는 ko.json 에 모은다."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "ui" / "src"
# 개발용 가짜 백엔드는 빌드에 들어가지 않고 일부러 파일 경로를 읽는다
EXCLUDE = {SRC / "dev"}

COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|\boklch\(")
FONT_DECL = re.compile(r"font-family\s*:(?!\s*var\()")
IMAGE_PATH = re.compile(r"assets/character|\.(svg|png|jpe?g)[\"'?]")
HANGUL = re.compile(r"[가-힣]")


def ui_files(*exts):
    for f in SRC.rglob("*"):
        if f.suffix in exts and not any(ex in f.parents for ex in EXCLUDE):
            yield f


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"\{/\*.*?\*/\}", "", text, flags=re.S)
    return re.sub(r"(^|\s)//.*", "", text)


def test_no_hardcoded_colors_fonts_or_image_paths():
    problems = []
    for f in ui_files(".ts", ".tsx", ".css"):
        text = strip_comments(f.read_text(encoding="utf-8"))
        for pattern, what in ((COLOR, "색"), (FONT_DECL, "글꼴"), (IMAGE_PATH, "그림 경로")):
            for m in pattern.finditer(text):
                problems.append(f"{f.relative_to(ROOT)}: {what} {m.group(0)!r}")
    assert not problems, problems


def test_no_korean_text_in_components():
    """사용자에게 보이는 문구는 ko.json 에만. 주석은 괜찮다."""
    problems = []
    for f in ui_files(".ts", ".tsx"):
        for n, line in enumerate(strip_comments(f.read_text(encoding="utf-8")).splitlines(), 1):
            if HANGUL.search(line):
                problems.append(f"{f.relative_to(ROOT)}:{n}: {line.strip()}")
    assert not problems, problems


def test_every_used_key_exists():
    ko = json.loads((SRC / "i18n" / "ko.json").read_text(encoding="utf-8"))
    used = set()
    for f in ui_files(".ts", ".tsx"):
        used |= set(re.findall(r"\bt\(\s*\"([\w.]+)\"", f.read_text(encoding="utf-8")))
    missing = sorted(k for k in used if k not in ko)
    assert not missing, missing


def test_backend_error_codes_have_text():
    ko = json.loads((SRC / "i18n" / "ko.json").read_text(encoding="utf-8"))
    codes = {"unexpected", "engine_missing", "no_inputs"}
    for py in (ROOT / "app").rglob("*.py"):
        codes |= set(re.findall(r"ToolError\(\s*\"(\w+)\"", py.read_text(encoding="utf-8")))
    for code in codes:
        assert f"error.{code}.title" in ko and f"error.{code}.hint" in ko, code
    for tool in (ROOT / "app" / "tools").glob("*/tool.py"):
        text = tool.read_text(encoding="utf-8")
        # ctx.progress(x, "코드") 와 media.run_ffmpeg(..., (구간), "코드")
        msgs = re.findall(r"ctx\.progress\([^,]+,\s*\"(\w+)\"", text) + re.findall(r"\),\s*\"(\w+)\"\)", text)
        for msg in [m for m in msgs if "_" in m]:  # 진행 문구 코드는 모두 '무엇_어떻게' 꼴(예: dl_merging)
            assert f"message.{msg}" in ko, msg
