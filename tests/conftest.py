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


# 여러 갈래로 나눠 돌릴 때(pytest -n 4 --dist loadgroup) 컴퓨터에 하나뿐인 것을 쓰는 시험은
# 같은 갈래에서 차례로 돈다. 화면 녹화는 한 번에 하나만, 음성 인식·목소리 모델은 CPU를 다 써서
# 서로 겹치면 '빨라야 한다' 시험이 틀어진다.
_SERIAL_GROUPS = {
    "capture": ("test_tier3_media.py", "test_live_record.py", "test_capture.py"),
    "window": ("e2e/", "test_clipboard_paste.py", "test_titlebar.py", "test_instance.py"),
    "ml": ("test_tier2_speech.py", "test_diarize.py", "test_voice.py", "test_spellfix.py"),
    "hancom": ("test_doc_tools.py",),
}


def pytest_collection_modifyitems(items):
    for item in items:
        rel = Path(str(item.fspath)).relative_to(ROOT / "tests").as_posix()
        if rel.startswith("e2e/") and "record" in item.name:
            item.add_marker(pytest.mark.xdist_group("capture"))
            continue
        for group, prefixes in _SERIAL_GROUPS.items():
            if any(rel.startswith(p) for p in prefixes):
                item.add_marker(pytest.mark.xdist_group(group))
                break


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
