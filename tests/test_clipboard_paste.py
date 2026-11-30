"""클립보드에서 넣기(Ctrl+V·[클립보드에서 가져오기]). 사용자의 실제 클립보드는 건드리지 않게 내용을 흉내 낸다."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.api import Api
from app.core import capture, clipboard, paths


@pytest.fixture
def api():
    a = Api()
    yield a
    a._media.stop()


def fake(monkeypatch, content):
    monkeypatch.setattr(clipboard, "grab", lambda: content)


def test_image_becomes_png_input(monkeypatch, api, tmp_path):
    fake(monkeypatch, Image.new("RGB", (64, 40), (200, 30, 30)))
    [p] = api.clipboard_inputs()
    p = Path(p)
    assert p.parent == clipboard.folder() and p.name.startswith("클립보드 그림 ") and p.suffix == ".png"
    with Image.open(p) as im:
        assert im.size == (64, 40)
    # 그림 도구에 넣어 바꾸면 결과는 앱 데이터 폴더가 아니라 사진\미니프로그램천국
    pics = tmp_path / "사진"
    monkeypatch.setattr(paths, "pictures_dir", lambda: pics)
    [job] = api.run_tool("image_convert", [str(p)], {"format": "jpg"})
    assert api._queue.wait_all(30)
    done = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert done["state"] == "done", done["error"]
    out = Path(done["outputs"][0])
    assert out.parent == pics / paths.APP_NAME and out.name.endswith("_변환.jpg")


def test_copied_files_are_used_as_is(monkeypatch, api, workdir):
    a = workdir / "사진 1.png"
    Image.new("RGB", (10, 10)).save(a)
    fake(monkeypatch, [str(a), str(workdir / "없는 파일.png")])
    assert api.clipboard_inputs() == [str(a)]  # 없는 파일은 뺀다
    assert api.filter_inputs("image_convert", api.clipboard_inputs()) == [str(a)]


def test_nothing_to_paste(monkeypatch, api):
    fake(monkeypatch, None)
    assert api.clipboard_inputs() == []
    assert api.capture_from_clipboard() is None


def test_capture_opens_clipboard_image_and_keeps_history(monkeypatch, api):
    fake(monkeypatch, Image.new("RGBA", (120, 80), (0, 0, 255, 255)))
    shot = api.capture_from_clipboard()
    assert shot and (shot["width"], shot["height"]) == (120, 80) and shot["url"].startswith("http://")
    assert capture.history(1, 60)["items"][0]["id"] == shot["id"]  # 지난 캡처에도 남음


def test_capture_from_copied_image_file(monkeypatch, api, workdir):
    f = workdir / "스크린샷.png"
    Image.new("RGB", (33, 22)).save(f)
    fake(monkeypatch, [str(f)])
    shot = api.capture_from_clipboard()
    assert (shot["width"], shot["height"]) == (33, 22)


def test_status_is_cheap_and_boolean(api):
    s = api.clipboard_status()
    assert set(s) == {"image", "files"} and all(isinstance(v, bool) for v in s.values())
