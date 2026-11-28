"""화면이 부르는 API와 실제 시험 도구(demo_wait)."""

import os
import stat
from pathlib import Path

import pytest

from app.api import Api
from app.core import assets, paths

from conftest import make_file


@pytest.fixture
def api():
    return Api()


def test_bootstrap_has_everything_the_ui_needs(api):
    boot = api.bootstrap()
    assert boot["app"]["name"] == "미니프로그램천국"
    assert len(boot["categories"]) == 8
    assert any(t["id"] == "demo_wait" for t in boot["tools"])
    assert set(boot["themes"]) == {"light", "dark", "accents", "palettes", "fonts"}
    assert boot["themes"]["palettes"][0]["id"] == "default" and boot["themes"]["fonts"][0]["id"] == "pretendard"
    assert all(boot["characters"][n] for n in assets.CHARACTER_NAMES)
    assert boot["settings"]["theme"] == "system"


def test_demo_tool_real_run(api, workdir):
    src = make_file(workdir, "가족 여행 🎉.mp4")
    [job] = api.run_tool("demo_wait", [str(src)], {"seconds": 1})
    assert job["state"] in ("queued", "running")
    assert api._queue.wait_all(10)
    [done] = api.list_jobs()
    assert done["state"] == "done"
    out = Path(done["outputs"][0])
    assert out == workdir / "가족 여행 🎉_시험.txt"
    assert "가족 여행 🎉.mp4" in out.read_text(encoding="utf-8")
    assert api._settings.get("recents")[0] == "demo_wait"


def test_demo_tool_fail_option(api, workdir):
    src = make_file(workdir, "a.txt")
    api.run_tool("demo_wait", [str(src)], {"seconds": 1, "outcome": "fail"})
    assert api._queue.wait_all(10)
    [job] = api.list_jobs()
    assert job["state"] == "failed" and job["error"]["code"] == "demo_failed"
    assert sorted(p.name for p in workdir.iterdir()) == ["a.txt"]


def test_run_requires_existing_inputs(api, workdir):
    with pytest.raises(ValueError):
        api.run_tool("demo_wait", [str(workdir / "없는 파일.mp4")], {})


def test_output_folder_setting(api, workdir, tmp_path):
    out_dir = tmp_path / "결과 모음"
    api.set_settings({"output_mode": "folder", "output_folder": str(out_dir)})
    src = make_file(workdir, "b.txt")
    api.run_tool("demo_wait", [str(src)], {"seconds": 1})
    assert api._queue.wait_all(10)
    assert Path(api.list_jobs()[0]["outputs"][0]).parent == out_dir


def test_readonly_source_folder_falls_back(api, workdir, monkeypatch, tmp_path):
    fallback = tmp_path / "문서" / "미니프로그램천국"
    monkeypatch.setattr(paths, "fallback_output_dir", lambda: fallback)
    monkeypatch.setattr("app.core.files.is_writable_dir", lambda folder: Path(folder) != workdir)
    src = make_file(workdir, "c.txt")
    api.run_tool("demo_wait", [str(src)], {"seconds": 1})
    assert api._queue.wait_all(10)
    assert Path(api.list_jobs()[0]["outputs"][0]).parent == fallback


def test_recommend_and_filter(api, workdir):
    mp4 = make_file(workdir, "a.mp4")
    assert "demo_wait" in api.recommend([str(mp4)])
    assert api.recommend([str(workdir / "없음.mp4")]) == []
    assert api.filter_inputs("demo_wait", [str(mp4), str(workdir)]) == [str(mp4)]


def test_favorites_toggle(api):
    assert api.toggle_favorite("demo_wait")["favorites"] == ["demo_wait"]
    assert api.toggle_favorite("demo_wait")["favorites"] == []
    assert api.toggle_favorite("없는도구")["favorites"] == []


def test_describe_files(api, workdir):
    f = make_file(workdir, "사진.HEIC", b"x" * 10)
    [info] = api.describe_files([str(f), str(workdir / "없음")])
    assert info == {"path": str(f), "name": "사진.HEIC", "size": 10, "mime": "image/heic", "is_dir": False}
