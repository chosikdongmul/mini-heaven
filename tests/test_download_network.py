"""실제 유튜브에서 받아 보는 시험(인터넷 필요). 기본 실행에서는 빠지고, 이렇게 돌린다:

    python -m pytest -m network

용량을 줄이려고 앞 4초만 받는다(--download-sections). 형식 고르기·합치기·MP3 변환·재생목록·
H.264 바꾸기·저장 위치로 옮기기는 실제 도구 코드 그대로다.
시험 영상: 블렌더 재단 공식 채널의 Big Buck Bunny(CC-BY), Blender Conference 재생목록.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, media, paths
from app.core.registry import Registry

pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(engines.find("yt-dlp") is None or engines.find("ffmpeg") is None, reason="yt-dlp·FFmpeg 없음"),
]

VIDEO = "https://www.youtube.com/watch?v=YE7VzlLtp-4"
PLAYLIST = "https://www.youtube.com/playlist?list=PLa1F2ddGya_8u-HEvmfCVuS_OImW8HaLd"
GONE = "https://www.youtube.com/watch?v=BaW_jenozKc"

WRAPPER = '''
from app.tools.media_download import tool as dl

EXTRA = {extra!r}

def run(ctx, inputs, options):
    folder = dl.download(ctx, options["url"], options, extra=EXTRA)
    if options.get("format", "mp4") == "mp4" and options.get("h264"):
        dl.to_h264(ctx, folder)
'''


def make_api(tmp_path: Path, extra: list[str]) -> tuple[Api, Path]:
    tools = tmp_path / "tools"
    tool = tools / "dl_test"
    tool.mkdir(parents=True)
    manifest = json.loads((paths.TOOLS_DIR / "media_download" / "manifest.json").read_text(encoding="utf-8"))
    manifest["id"] = "dl_test"
    (tool / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (tool / "tool.py").write_text(WRAPPER.format(extra=extra), encoding="utf-8")
    api = Api(registry=Registry(tools))
    out = tmp_path / "받은 파일 📥"
    api.set_settings({"output_mode": "folder", "output_folder": str(out)})
    return api, out


def run(api, options, timeout=300):
    api.clear_finished()
    [job] = api.run_tool("dl_test", [], options)
    assert api._queue.wait_all(timeout)
    return api._queue.get(job["id"])


@pytest.fixture
def short(tmp_path):
    return make_api(tmp_path, ["--download-sections", "*0-4"])


def test_mp4_1080p(short):
    api, out = short
    job = run(api, {"url": VIDEO, "format": "mp4", "quality": "1080"})
    assert job.state == "done", job.error
    [video] = [Path(p) for p in job.outputs]
    assert video.name == "Big Buck Bunny.mp4" and video.parent == out
    info = media.probe(video)
    assert info["height"] == 1080 and info["vcodec"] in ("h264", "vp9") and info["has_audio"]
    assert 3 <= info["duration"] <= 6
    assert [p.name for p in out.iterdir()] == ["Big Buck Bunny.mp4"]  # 임시 폴더가 남지 않음


def test_720p_prefers_h264_and_h264_option(short):
    api, _ = short
    job = run(api, {"url": VIDEO, "format": "mp4", "quality": "720"})
    assert job.state == "done", job.error
    info = media.probe(job.outputs[0])
    assert (info["height"], info["vcodec"]) == (720, "h264")
    job = run(api, {"url": VIDEO, "format": "mp4", "quality": "1080", "h264": True})
    assert job.state == "done", job.error
    info = media.probe(job.outputs[0])
    assert (info["height"], info["vcodec"]) == (1080, "h264")
    assert Path(job.outputs[0]).name == "Big Buck Bunny (2).mp4"  # 같은 이름은 번호


def test_mp3_with_thumbnail(short):
    api, _ = short
    job = run(api, {"url": VIDEO, "format": "mp3", "audio_quality": "320", "thumbnail": True})
    assert job.state == "done", job.error
    names = sorted(Path(p).suffix for p in job.outputs)
    assert names == [".jpg", ".mp3"]
    mp3 = next(Path(p) for p in job.outputs if p.endswith(".mp3"))
    info = media.probe(mp3)
    assert info["acodec"] == "mp3" and not info["has_video"]


def test_playlist(tmp_path):
    api, out = make_api(tmp_path, ["--download-sections", "*0-3", "--playlist-items", "1-2"])
    job = run(api, {"url": PLAYLIST, "format": "m4a", "playlist": True})
    assert job.state == "done", job.error
    files = [Path(p) for p in job.outputs]
    assert len(files) == 2 and all(f.suffix == ".m4a" for f in files)
    assert sorted(out.iterdir()) == sorted(files)  # 폴더 없이 파일로 바로
    assert sorted(f.name[:4] for f in files) == ["001 ", "002 "]


def test_unavailable_video_fails_clearly(short):
    api, out = short
    job = run(api, {"url": GONE})
    assert job.state == "failed" and job.error["code"] == "dl_unavailable"
    assert job.error["params"]["update_retry"] is False
    assert not any(out.iterdir()) if out.exists() else True


def test_cancel_removes_partial_folder(tmp_path):
    api, out = make_api(tmp_path, ["--limit-rate", "200K"])
    [job] = api.run_tool("dl_test", [], {"url": VIDEO, "format": "mp4", "quality": "480"})
    deadline = time.time() + 60
    while api._queue.get(job["id"]).progress < 0.02 and time.time() < deadline:
        time.sleep(0.1)
    assert not any(".mh-partial" in p.name for p in out.iterdir())  # 받는 동안 저장 폴더에 임시 폴더가 안 보임
    api.cancel_job(job["id"])
    assert api._queue.wait_all(30)
    assert api._queue.get(job["id"]).state == "canceled"
    assert list(out.iterdir()) == []
    shutil.rmtree(out, ignore_errors=True)


def test_engine_update_brings_ytdlp_to_latest(tmp_path, monkeypatch):
    """설정의 '엔진 업데이트'와 같은 함수: 옛 yt-dlp를 깔아 둔 폴더에서 최신으로 바뀌는지."""
    from app.core import updater

    folder = tmp_path / "engines"
    (folder / "deno").mkdir(parents=True)
    shutil.copy2(engines.find("deno"), folder / "deno" / "deno.exe")  # Deno는 이미 최신
    releases = json.load(updater._open("https://api.github.com/repos/yt-dlp/yt-dlp/releases?per_page=3", accept_json=True))
    old = releases[1]
    url = updater.asset(old, r"yt-dlp\.exe")["browser_download_url"]
    updater.download(url, folder / "yt-dlp" / "yt-dlp.exe")
    monkeypatch.setenv("MINIHEAVEN_ENGINES", str(folder))
    before = engines.version("yt-dlp")
    assert before == old["tag_name"]

    api = Api()
    result = api.update_engines()
    assert result["ok"], result
    latest_tag = updater.latest("yt-dlp/yt-dlp")["tag_name"]
    assert engines.version("yt-dlp") == latest_tag != before
    assert result["updated"][0]["id"] == "yt-dlp"
    assert api.update_engines()["updated"] == []  # 다시 누르면 이미 최신
