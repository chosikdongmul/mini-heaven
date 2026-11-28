"""영상 편집: 여러 편집을 한 번에(마지막에 한 번만 압축)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, media
from app.core.jobs import ToolError

FIX = Path(__file__).parent / "fixtures" / "media"
pytestmark = pytest.mark.skipif(engines.find("ffmpeg") is None, reason="FFmpeg 없음")


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def samples(workdir):
    for f in FIX.iterdir():
        shutil.copy2(f, workdir / f.name)
    return workdir


@pytest.fixture
def video(workdir):
    """20초 1280×720, 소리 있음"""
    path = workdir / "여행 영상 🎬.mp4"
    engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=20",
        "-f", "lavfi", "-i", "sine=frequency=500:duration=20", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(path),
    ], timeout=300)
    return path


def run(api, inputs, options=None, timeout=300):
    api.clear_finished()
    jobs = api.run_tool("video_edit", [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(timeout)
    ids = {j["id"] for j in jobs}
    return [j for j in api.list_jobs() if j["id"] in ids]


def ok(api, inputs, options=None):
    jobs = run(api, inputs, options)
    for j in jobs:
        assert j["state"] == "done", j["error"]
    return [Path(o) for j in jobs for o in j["outputs"]]


def failed(api, inputs, options=None):
    [job] = run(api, inputs, options)
    assert job["state"] == "failed", job
    return job["error"]["code"]


def volume_at(path: Path, start: float, length: float = 0.4) -> float:
    out = engines.capture("ffmpeg", ["-hide_banner", "-ss", str(start), "-t", str(length), "-i", str(path),
                                     "-af", "volumedetect", "-f", "null", "-"])
    return float(re.search(rb"mean_volume: (-?[\d.]+) dB", out.stderr).group(1))


def brightness_at(path: Path, t: float) -> float:
    out = engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                                     "-vf", "scale=32:32,format=gray", "-f", "rawvideo", "pipe:1"])
    return sum(out.stdout) / max(len(out.stdout), 1)


def test_everything_at_once_fits_size(api, video):
    opts = {
        "segments": [[2, 6], [10, 14]], "rotate": "90", "crop": "1:1", "speed": "2", "fade_in": 0.5,
        "denoise": "light", "volume": 50, "size": "custom", "size_mb": 1,
    }
    [out] = ok(api, [video], opts)
    assert out.name == "여행 영상 🎬_편집.mp4"
    assert out.stat().st_size <= 1024 * 1024
    info = media.probe(out)
    assert info["vcodec"] == "h264" and info["has_audio"]
    assert abs(info["duration"] - 4) < 0.3  # 8초를 2배속
    assert info["width"] == info["height"]  # 정사각형


def test_segments_join_and_fades(api, video):
    [out] = ok(api, [video], {"segments": [[0, 3], [8, 11]], "fade_in": 1, "fade_out": 1})
    info = media.probe(out)
    assert abs(info["duration"] - 6) < 0.3 and info["width"] == 1280
    assert brightness_at(out, 0) < 20 < brightness_at(out, 3)  # 처음은 검은 화면에서 나타남
    assert volume_at(out, 0, 0.2) < volume_at(out, 3) - 10


def test_portrait_resolution_uses_short_side(api, video):
    [out] = ok(api, [video], {"rotate": "270", "resolution": "480"})
    info = media.probe(out)
    assert info["width"] == 480 and info["height"] in (852, 854)  # 짝수로 맞춤


def test_sound_only_change_copies_video(api, video):
    [out] = ok(api, [video], {"volume": 200})
    assert volume_at(out, 5) > volume_at(video, 5) + 4
    [muted] = ok(api, [video], {"audio_mode": "mute"})
    info = media.probe(muted)
    assert not info["has_audio"] and info["vcodec"] == "h264" and abs(info["duration"] - 20) < 0.2


def test_audio_file(api, samples):
    src = samples / "노래 샘플.mp3"
    [out] = ok(api, [src], {"segments": [[0.5, 2.5]], "speed": "0.5", "rotate": "90", "size": "mail"})
    info = media.probe(out)
    assert out.suffix == ".mp3" and not info["has_video"]
    assert abs(info["duration"] - 4) < 0.3  # 2초를 0.5배속 (화면 옵션은 무시)


def test_nothing_to_do_and_bad_target(api, video):
    assert failed(api, [video], {}) == "nothing_to_do"
    assert failed(api, [video], {"rotate": "0", "crop": "none"}) == "nothing_to_do"


def test_needed_engines_and_plan():
    from app.core.registry import Registry

    tool = Registry().get("video_edit").load()
    assert tool.needed_engines({"audio_mode": "keep"}) == ["ffmpeg"]
    assert "model_mdx" in tool.needed_engines({"audio_mode": "inst"})
    info = {"duration": 10.0, "has_video": True, "has_audio": True, "sample_rate": 48000}
    with pytest.raises(ToolError) as e:
        tool.plan(info, {"segments": [[0, 10]], "volume": 100})
    assert e.value.code == "nothing_to_do"
    with pytest.raises(ToolError) as e:
        tool.plan({**info, "duration": 600.0}, {"size": "custom", "size_mb": 1})  # 10분을 1MB로
    assert e.value.code == "too_small_target"
    p = tool.plan(info, {"segments": [[0, 10]], "volume": 120})
    assert p["whole"] and not p["video_changed"] and p["audio_changed"]


@pytest.mark.skipif(engines.find("model_mdx") is None, reason="보컬 분리 모델 없음")
def test_vocal_removal_inside_edit(api, samples):
    src = samples / "가족 여행 🎉.mp4"
    [out] = ok(api, [src], {"segments": [[0, 2]], "audio_mode": "inst"})
    info = media.probe(out)
    assert info["has_video"] and info["has_audio"] and abs(info["duration"] - 2) < 0.3
