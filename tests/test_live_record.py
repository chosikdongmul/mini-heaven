"""실시간 방송 녹화(영상·음원 다운로드): 지금부터 녹화 → '끝내고 저장'이면 받은 데까지 MP4/M4A로, 취소면 버림.

인터넷 없이: yt-dlp 대신 실시간으로 쌓이는 MPEG-TS 조각(.part)을 만드는 가짜 엔진으로 도구 코드 그대로 시험한다.
실제 방송은 -m network 로(Lofi Girl 24시간 방송).
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, media, ytdlp

need_ff = pytest.mark.skipif(engines.find("ffmpeg") is None, reason="FFmpeg 없음")
LIVE = "https://www.youtube.com/@LofiGirl/live"


def test_live_args():
    assert ytdlp.live_format_args({"format": "mp4", "quality": "720"}) == ["-f", "bv*[height<=720]+ba/b[height<=720]/b"]
    assert ytdlp.live_format_args({"format": "mp4", "quality": "best"}) == ["-f", "bv*+ba/b/b"]
    assert ytdlp.live_format_args({"format": "mp3"}) == ["-f", "ba/b"]
    args = ytdlp.live_args(LIVE, {"format": "mp4"}, "C:/out")
    assert "--hls-use-mpegts" in args and args[-2:] == ["--", LIVE]  # 끊어도 쓸 수 있는 TS 로 쌓기


@pytest.fixture
def fake_live(monkeypatch):
    """yt-dlp 대신: -P 폴더에 '방송 제목.mp4.part'(TS)를 만들고, 끊길 때까지 기다린다(끊기면 Cancelled)."""
    real_run = engines.run

    def run(engine_id, args, cancel, on_line=None, env=None):
        if engine_id != "yt-dlp":
            return real_run(engine_id, args, cancel=cancel, on_line=on_line, env=env)
        outdir = Path(args[args.index("-P") + 1])
        part = outdir / "라이브 방송 2026-11-27 15_05.mp4.part"
        engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
                                   "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-preset", "ultrafast",
                                   "-c:a", "aac", "-shortest", "-f", "mpegts", str(part)], timeout=120)
        if cancel.wait(30):
            raise engines.Cancelled()
        return 0

    monkeypatch.setattr(engines, "run", run)


def start(api, tmp_path, **options):
    out = tmp_path / "받은 파일"
    api.set_settings({"output_mode": "folder", "output_folder": str(out), "download_folder": str(out)})
    api.clear_finished()
    [job] = api.run_tool("media_download", [], {"url": LIVE, "live": True, **options})
    deadline = time.time() + 30
    while time.time() < deadline and not api._tool_module("media_download").LIVE_STOPS.get(job["id"]):
        time.sleep(0.1)
    time.sleep(2)
    return job


def finished(api, job):
    assert api._queue.wait_all(120)
    return next(j for j in api.list_jobs() if j["id"] == job["id"])


@need_ff
def test_stop_saves_what_was_recorded(tmp_path, fake_live):
    api = Api()
    job = start(api, tmp_path)
    assert api.live_stop(job["id"]) is True
    j = finished(api, job)
    assert j["state"] == "done", j["error"]
    assert j["note"]["code"] == "dl_live_saved"
    [out] = [Path(p) for p in j["outputs"]]
    assert out.name == "라이브 방송 2026-11-27 15_05.mp4"           # .part 를 떼고 MP4로
    info = media.probe(out)
    assert info["vcodec"] == "h264" and info["acodec"] == "aac" and abs(info["duration"] - 6) < 0.5
    assert not list((tmp_path / "받은 파일").rglob("*.part"))
    assert api.live_stop(job["id"]) is False                           # 끝난 작업에는 신호가 없다


@need_ff
def test_audio_only_live(tmp_path, fake_live):
    api = Api()
    job = start(api, tmp_path, format="mp3")
    api.live_stop(job["id"])
    j = finished(api, job)
    [out] = [Path(p) for p in j["outputs"]]
    info = media.probe(out)
    assert out.suffix == ".mp3" and not info["has_video"] and info["acodec"] == "mp3"


@need_ff
def test_cancel_throws_recording_away(tmp_path, fake_live):
    api = Api()
    job = start(api, tmp_path)
    api.cancel_job(job["id"])
    j = finished(api, job)
    assert j["state"] == "canceled" and j["outputs"] == []
    assert not [p for p in (tmp_path / "받은 파일").rglob("*") if p.is_file()]


@pytest.mark.network
@pytest.mark.skipif(engines.find("yt-dlp") is None, reason="yt-dlp 없음")
def test_real_live_stream(tmp_path):
    api = Api()
    info = api.download_info(LIVE)
    if not info.get("live"):
        pytest.skip("지금 방송 중이 아님")
    job = start(api, tmp_path, quality="480")
    time.sleep(8)
    api.live_stop(job["id"])
    j = finished(api, job)
    assert j["state"] == "done", j["error"]
    out = media.probe(j["outputs"][0])
    assert out["has_video"] and out["has_audio"] and out["duration"] > 5
