import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# 한국어 윈도우 콘솔(cp949)에서 이모지가 든 출력이 깨지지 않게
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """설정 파일이 실제 %APPDATA%를 건드리지 않게."""
    home = tmp_path / "home"
    monkeypatch.setenv("MINIHEAVEN_HOME", str(home))
    return home


@pytest.fixture
def workdir(tmp_path):
    """원본 파일을 둘 작업 폴더. 한글·띄어쓰기·이모지 이름을 일부러 쓴다."""
    folder = tmp_path / "작업 폴더 📁"
    folder.mkdir()
    return folder


def make_file(folder: Path, name: str, content: bytes = b"sample") -> Path:
    path = folder / name
    path.write_bytes(content)
    os.utime(path, (1_700_000_000, 1_700_000_000))
    return path
