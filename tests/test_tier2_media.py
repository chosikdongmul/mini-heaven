"""5단계 영상·오디오 2차 도구: 용량 줄이기, GIF·장면 캡처, 회전·배속·크롭, 페이드, 잡음 제거."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from PIL import Image

from app.api import Api
from app.core import engines, media

FIX = Path(__file__).parent / "fixtures" / "media"
MP4, MOV, MP3, WAV = "가족 여행 🎉.mp4", "회의 녹화.mov", "노래 샘플.mp3", "목소리 녹음.wav"
pytestmark = pytest.mark.skipif(engines.find("ffmpeg") is None, reason="FFmpeg 없음")


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def samples(workdir):
    for f in FIX.iterdir():
        shutil.copy2(f, workdir / f.name)
    return workdir


def run(api, tool, inputs, options=None, timeout=300):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(timeout)
    ids = {j["id"] for j in jobs}
    return [j for j in api.list_jobs() if j["id"] in ids]


def ok(api, tool, inputs, options=None):
    jobs = run(api, tool, inputs, options)
    for j in jobs:
        assert j["state"] == "done", j["error"]
    return [Path(o) for j in jobs for o in j["outputs"]]


def failed(api, tool, inputs, options=None):
    [job] = run(api, tool, inputs, options)
    assert job["state"] == "failed", job
    return job["error"]["code"]


@pytest.fixture
def big_video(workdir):
    """20초 720p, 일부러 높은 화질로 크게(약 10MB 이상)."""
    path = workdir / "큰 영상 🎬.mp4"
    engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=20",
        "-f", "lavfi", "-i", "sine=frequency=500:duration=20", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "8",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(path),
    ], timeout=300)
    return path


# ---------- 용량 줄이기 ----------

def test_compress_to_custom_size(api, big_video):
    assert big_video.stat().st_size > 3 * 1024 * 1024
    [out] = ok(api, "video_compress", [big_video], {"target": "custom", "size_mb": 3})
    assert out.name == "큰 영상 🎬_줄이기.mp4"
    assert out.stat().st_size <= 3 * 1024 * 1024
    info = media.probe(out)
    assert info["vcodec"] == "h264" and info["has_audio"] and abs(info["duration"] - 20) < 0.3


def test_compress_auto_lowers_resolution(api, big_video):
    [out] = ok(api, "video_compress", [big_video], {"target": "custom", "size_mb": 1})
    assert out.stat().st_size <= 1024 * 1024
    assert media.probe(out)["height"] < 720


def test_compress_errors(api, samples, big_video):
    assert failed(api, "video_compress", [samples / MP4], {"target": "mail"}) == "already_small"
    long = big_video.with_name("긴 영상.mp4")  # 2분짜리를 1MB로: 영상에 쓸 몫이 너무 적다
    engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=120",
                               "-f", "lavfi", "-i", "sine=duration=120", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "15",
                               "-c:a", "aac", "-shortest", str(long)], timeout=300)
    assert failed(api, "video_compress", [long], {"target": "custom", "size_mb": 1}) == "too_small_target"


# ---------- GIF·장면 캡처 ----------

def test_gif(api, samples):
    [out] = ok(api, "video_gif", [samples / MP4], {"mode": "gif", "start": 1, "length": 2, "width": "320", "fps": "10"})
    assert out.name == "가족 여행 🎉_GIF.gif"
    with Image.open(out) as im:
        assert im.format == "GIF" and im.width == 320 and im.n_frames >= 18


def test_frames(api, samples):
    outs = ok(api, "video_gif", [samples / MP4], {"mode": "frames", "interval": 2})
    assert [o.name for o in outs] == [f"가족 여행 🎉_장면_00분{s:02d}초.jpg" for s in (0, 2, 4)]


def test_gif_bad_start(api, samples):
    assert failed(api, "video_gif", [samples / MP4], {"mode": "gif", "start": 30}) == "bad_time"


# ---------- 회전·배속·크롭 ----------

def test_rotate_and_vertical_crop(api, samples):
    [r] = ok(api, "video_transform", [samples / MP4], {"rotate": "90"})
    info = media.probe(r)
    assert (info["width"], info["height"]) == (360, 640)
    [c] = ok(api, "video_transform", [samples / MP4], {"crop": "9:16"})
    info = media.probe(c)
    assert abs(info["width"] / info["height"] - 9 / 16) < 0.02 and info["height"] == 360


def test_speed(api, samples):
    [fast] = ok(api, "video_transform", [samples / MP4], {"speed": "2"})
    info = media.probe(fast)
    assert abs(info["duration"] - 3.0) < 0.2 and info["has_audio"]
    [slow] = ok(api, "video_transform", [samples / MOV], {"speed": "0.5", "flip": True})
    assert abs(media.probe(slow)["duration"] - 8.0) < 0.3


def test_transform_nothing(api, samples):
    assert failed(api, "video_transform", [samples / MP4], {}) == "nothing_to_do"


# ---------- 페이드 ----------

def volume_at(path: Path, start: float, length: float = 0.4) -> float:
    out = engines.capture("ffmpeg", ["-hide_banner", "-ss", str(start), "-t", str(length), "-i", str(path),
                                     "-af", "volumedetect", "-f", "null", "-"])
    return float(re.search(rb"mean_volume: (-?[\d.]+) dB", out.stderr).group(1))


def test_fade(api, samples):
    [out] = ok(api, "audio_fade", [samples / WAV], {"fade_in": 1.5, "fade_out": 1.5})
    middle = volume_at(out, 1.8)
    assert volume_at(out, 0.0, 0.3) < middle - 10  # 처음은 훨씬 작게
    assert volume_at(out, 3.7, 0.3) < middle - 10  # 끝도
    [video] = ok(api, "audio_fade", [samples / MP4], {"fade_in": 1, "fade_out": 0})
    assert media.probe(video)["vcodec"] == "h264"


# ---------- 잡음 제거 ----------

def band_volume(path: Path, low: int | None = None, high: int | None = None) -> float:
    f = ",".join(x for x in (f"highpass=f={low}" if low else "", f"lowpass=f={high}" if high else "") if x)
    out = engines.capture("ffmpeg", ["-hide_banner", "-i", str(path), "-af", f + ",volumedetect", "-f", "null", "-"])
    return float(re.search(rb"mean_volume: (-?[\d.]+) dB", out.stderr).group(1))


def test_denoise_reduces_noise_keeps_voice(api, workdir):
    """300Hz 소리(목소리 대신) 위에 백색 잡음: 높은 대역(잡음)은 크게 줄고 낮은 대역(소리)은 남는다."""
    noisy = workdir / "잡음 섞인 녹음.wav"
    engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "anoisesrc=color=white:amplitude=0.05:duration=4",
        "-f", "lavfi", "-i", "sine=frequency=300:duration=4", "-filter_complex", "[1]volume=0.3[s];[0][s]amix=inputs=2:normalize=0",
        "-ac", "1", "-c:a", "pcm_s16le", str(noisy),
    ])
    for strength, drop in (("light", 5), ("strong", 15)):
        [out] = ok(api, "audio_denoise", [noisy], {"strength": strength})
        assert band_volume(out, low=2000) < band_volume(noisy, low=2000) - drop, strength
        assert abs(band_volume(out, high=500) - band_volume(noisy, high=500)) < 3, strength
