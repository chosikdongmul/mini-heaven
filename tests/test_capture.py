"""화면 캡처 백엔드: 찍기, 창 목록, 클립보드(원래 내용은 되돌려 놓음), 저장 도구."""

from __future__ import annotations

import time

import pytest
from PIL import Image

from app.api import Api
from app.core import capture, paths


def test_grab_primary_screen():
    img = capture.grab()
    assert img.width > 300 and img.height > 200 and img.mode == "RGB"
    part = capture.grab((0, 0, 120, 80))
    assert part.size == (120, 80)


def test_windows_list():
    wins = capture.windows()
    assert all(w["title"] and w["hwnd"] for w in wins)


def test_copy_to_clipboard_restores_previous():
    import win32clipboard

    win32clipboard.OpenClipboard()
    try:
        old = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT) else None
    finally:
        win32clipboard.CloseClipboard()
    try:
        assert capture.copy_to_clipboard(Image.new("RGB", (30, 20), (255, 0, 0)))
        win32clipboard.OpenClipboard()
        try:
            dib = win32clipboard.GetClipboardData(win32clipboard.CF_DIB)
        finally:
            win32clipboard.CloseClipboard()
        assert int.from_bytes(dib[4:8], "little") == 30 and int.from_bytes(dib[8:12], "little", signed=True) == 20
    finally:
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            if old is not None:
                win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, old)
        finally:
            win32clipboard.CloseClipboard()


def test_capture_tool_saves_png(tmp_path):
    api = Api()
    out = tmp_path / "캡처"
    api.set_settings({"output_mode": "folder", "output_folder": str(out)})
    shot = capture._save(Image.new("RGB", (64, 32), (0, 128, 0)))
    [job] = api.run_tool("screen_capture", [], {"shot": str(shot), "copy": False})
    assert api._queue.wait_all(30)
    job = api.list_jobs()[0]
    assert job["state"] == "done", job["error"]
    with Image.open(job["outputs"][0]) as im:
        assert im.size == (64, 32)
    # 앱이 찍지 않은 파일은 받지 않는다
    stranger = tmp_path / "남의 그림.png"
    Image.new("RGB", (5, 5)).save(stranger)
    api.clear_finished()
    api.run_tool("screen_capture", [], {"shot": str(stranger), "copy": False})
    assert api._queue.wait_all(30)
    assert api.list_jobs()[0]["error"]["code"] == "no_capture"


def test_pictures_default(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "pictures_dir", lambda: tmp_path / "사진")
    api = Api()
    assert api._output_dir(None, "pictures") == tmp_path / "사진" / paths.APP_NAME


# ---------- 지난 캡처(기록) ----------

def test_history_save_list_open_marks_delete(monkeypatch):
    from app.api import Api

    api = Api()
    ids = []
    for i in range(14):
        shot = capture._save(Image.new("RGB", (80 + i, 40), (i * 10, 0, 0)))
        ids.append(capture.item_id_of(shot))
        assert (shot.parent / "thumb.jpg").is_file()
    first = api.capture_history(1, 12)
    assert first["total"] == 14 and first["pages"] == 2 and len(first["items"]) == 12
    assert first["items"][0]["id"] == max(ids)  # 최근 것부터
    assert first["items"][0]["thumb"].startswith("http://127.0.0.1:")
    assert len(api.capture_history(2, 12)["items"]) == 2
    assert api.capture_history(99, 12)["page"] == 2  # 없는 쪽은 마지막 쪽으로

    # 표시 저장 → 다시 열면 표시·다시 하기 목록이 그대로, 원본 그림은 그대로
    target = ids[3]
    marks = [{"kind": "arrow", "pts": [[1, 2], [30, 20]], "color": "#e5383b", "size": 4, "font": 5}]
    redo = [{"kind": "box", "pts": [[5, 5], [20, 20]], "color": "#2a6fdb", "size": 2}]
    before = (capture.history_dir() / target / "shot.png").read_bytes()
    assert api.capture_save_marks(target, {"marks": marks, "redo": redo})
    item = api.capture_open(target)
    assert item["marks"] == marks and item["redo"] == redo and item["url"].startswith("http://")
    assert (capture.history_dir() / target / "shot.png").read_bytes() == before
    listed = {i["id"]: i for i in api.capture_history(1, 60)["items"]}
    assert listed[target]["marks"] == 1

    # 잘못된 번호는 기록 밖을 건드리지 못함
    for bad in ("../../settings", "..", "", "20261127-000000000-zzzzzz"):
        assert api.capture_open(bad) is None and not api.capture_save_marks(bad, {"marks": []}) and not api.capture_delete(bad)

    assert api.capture_delete(target) and api.capture_open(target) is None
    assert api.capture_clear() == 13 and api.capture_history(1)["total"] == 0


def test_history_keeps_latest_only(monkeypatch):
    monkeypatch.setattr(capture, "HISTORY_MAX", 5)
    for i in range(8):
        capture._save(Image.new("RGB", (10, 10)))
        time.sleep(0.002)
    assert capture.history(1, 60)["total"] == 5


def test_tool_saves_capture_from_history(tmp_path):
    from app.api import Api

    api = Api()
    out = tmp_path / "결과"
    api.set_settings({"output_mode": "folder", "output_folder": str(out)})
    shot = capture._save(Image.new("RGB", (64, 32), (0, 128, 0)))
    [job] = api.run_tool("screen_capture", [], {"shot": str(shot), "shot_id": capture.item_id_of(shot), "copy": False})
    assert api._queue.wait_all(30)
    done = api.list_jobs()[0]
    assert done["state"] == "done", done["error"]


# ---------- 여러 모니터 ----------

class _FakeShot:
    def __init__(self, box):
        self.size = (box["width"], box["height"])
        self.bgra = bytes(box["width"] * box["height"] * 4)


class _FakeMss:
    """모니터 두 대(왼쪽 주 모니터 2560×1440, 오른쪽 1920×1080)"""
    monitors = [
        {"left": 0, "top": 0, "width": 4480, "height": 1440},
        {"left": 2560, "top": 0, "width": 1920, "height": 1080},
        {"left": 0, "top": 0, "width": 2560, "height": 1440, "is_primary": True},
    ]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def grab(self, box):
        return _FakeShot(box)


def test_full_capture_takes_all_monitors(monkeypatch):
    monkeypatch.setattr(capture, "_mss", lambda: _FakeMss())
    mons = capture.monitors()
    assert [(m["index"], m["width"], m["primary"]) for m in mons] == [(1, 1920, False), (2, 2560, True)]
    assert capture.grab(monitor=0).size == (4480, 1440)  # 모든 모니터를 한 장으로
    assert capture.grab(monitor=1).size == (1920, 1080)
    assert capture.grab().size == (2560, 1440)  # 기본은 주 모니터(영역 선택 등)
    assert capture.primary_origin() == (0, 0)
    api = Api()
    shot = api.capture("full")
    assert (shot["width"], shot["height"]) == (4480, 1440)
    shot = api.capture("full", None, 1)
    assert (shot["width"], shot["height"]) == (1920, 1080)


def test_real_monitors_listed():
    mons = capture.monitors()
    assert mons and sum(m["primary"] for m in mons) >= 1
    full = capture.grab(monitor=0)
    assert full.width >= max(m["width"] for m in mons)


# ---------- 되돌리기 상태 저장 ----------

def test_marks_with_undo_states_roundtrip_and_trim(monkeypatch):
    shot = capture._save(Image.new("RGB", (40, 30)))
    item = capture.item_id_of(shot)
    a = {"kind": "box", "pts": [[1, 1], [9, 9]], "color": "#e5383b", "size": 3}
    b = {**a, "pts": [[11, 11], [19, 19]]}
    assert capture.save_marks(item, {"marks": [b], "past": [[], [a]], "future": [[]]})
    got = capture.open_item(item)
    assert got["marks"] == [b] and got["past"] == [[], [a]] and got["future"] == [[]]
    # 너무 크면 오래된 되돌리기부터 줄여서라도 저장
    monkeypatch.setattr(capture, "MARKS_MAX_BYTES", 3000)
    big = [[a] * 5 for _ in range(40)]
    assert capture.save_marks(item, {"marks": [a], "past": big, "future": []})
    got = capture.open_item(item)
    assert got["marks"] == [a] and 0 < len(got["past"]) < 40
