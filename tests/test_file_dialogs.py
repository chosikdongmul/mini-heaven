"""파일 고르기 창의 '파일 종류' 이름이 pywebview 가 받는 형식인지(가운뎃점 같은 글자가 있으면 창이 아예 안 열림)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from webview.util import parse_file_type

from app.core.registry import Registry

ROOT = Path(__file__).resolve().parents[1]


def _literal_filters() -> list[str]:
    found = []
    for py in (ROOT / "app").rglob("*.py"):
        # "이름 (*.확장자;...)" 꼴의 글자(중괄호가 든 f-string 은 도구별 시험에서 따로)
        found += re.findall(r'"([^"{}]+ \(\*[^"{}]*\))"', py.read_text(encoding="utf-8"))
    return found


@pytest.mark.parametrize("text", _literal_filters())
def test_literal_filters_are_valid(text):
    parse_file_type(text)


def test_pick_files_filters_for_every_tool():
    """도구마다 '지원하는 파일 (...)' 거르개를 만들어 본다(pick_files 와 같은 방식)."""
    for tool_id, tool in Registry().tools.items():
        exts = [p for p in tool.manifest["inputs"] if p.startswith(".")]
        if exts:
            parse_file_type("지원하는 파일 (" + ";".join(f"*{e}" for e in exts) + ")")


def test_found_some():
    assert len(_literal_filters()) >= 4
