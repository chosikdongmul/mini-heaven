"""계산기: 엔진(ui/src/tools/calculator/calc.ts)을 node 로 바로 돌려 확인한다(tests/js/calc_check.ts)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="node 없음")
def test_calc_engine():
    out = subprocess.run(["node", str(ROOT / "tests" / "js" / "calc_check.ts")], capture_output=True, cwd=ROOT, timeout=60)
    text = (out.stdout + out.stderr).decode("utf-8", "replace")
    assert out.returncode == 0, text
    assert "ok" in text


def test_calculator_tool_registered():
    from app.core.registry import Registry

    tool = Registry().get("calculator")
    assert tool.manifest["instant"] and tool.manifest["inputs_optional"] and tool.manifest["category"] == "etc"
