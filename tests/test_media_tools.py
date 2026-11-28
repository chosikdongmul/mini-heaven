"""1단계 영상·오디오 도구: tests/fixtures/media 샘플로 실제 변환한다(FFmpeg 필요).

완료 기준
- 샘플 MP4·MOV·MP3·WAV로 모든 도구가 결과를 낸다
- 정확 모드로 자른 구간 길이 오차 0.1초 이내
- 한글·띄어쓰기·이모지 파일명 처리
- 작업 취소 시 반쯤 만든 파일이 남지 않음
"""

from __future__ import annotations

import re
import shutil
import time
import urllib.request
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, media

FIXTURES = Path(__file__).parent / "fixtures" / "media"
MP4, MOV, SILENT = "가족 여행 🎉.mp4", "회의 녹화.mov", "소리 없는 영상.mp4"
MP3, WAV = "노래 샘플.mp3", "목소리 녹음.wav"

pytestmark = pytest.mark.skipif(engines.find("ffmpeg") is None, reason="FFmpeg 없음: scripts/fetch_engines.py --only ffmpeg")


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def samples(workdir):
    for f in FIXTURES.iterdir():
        shutil.copy2(f, workdir / f.name)
    return workdir


def run(api, tool, inputs, options=None, timeout=120):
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
    assert job["state"] == "failed"
    return job["error"]["code"]


def no_leftovers(folder: Path):
    assert not [p.name for p in folder.iterdir() if ".mh-partial" in p.name]


def mean_volume(path: Path) -> float:
    out = engines.capture("ffmpeg", ["-hide_banner", "-i", str(path), "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"])
    return float(re.search(rb"mean_volume: (-?[\d.]+) dB", out.stderr).group(1))


def loudness(path: Path) -> float:
    out = engines.capture("ffmpeg", ["-hide_banner", "-i", str(path), "-map", "0:a:0", "-af", "ebur128", "-f", "null", "-"])
    return float(re.findall(rb"I:\s+(-?[\d.]+) LUFS", out.stderr)[-1])


# ---------- 자르기 ----------

@pytest.mark.parametrize("name", [MP4, MOV, MP3, WAV])
def test_trim_accurate_within_0_1s(api, samples, name):
    src = samples / name
    [out] = ok(api, "media_trim", [src], {"segments": [[1.27, 3.43]], "mode": "accurate"})
    assert out.name == f"{src.stem}_자르기{src.suffix}"
    assert abs(media.probe(out)["duration"] - 2.16) <= 0.1
    no_leftovers(samples)


def test_trim_accurate_starts_at_right_frame(api, samples):
    """길이뿐 아니라 시작 위치도 맞는지: testsrc2 의 프레임 번호 대신 같은 위치의 원본 프레임과 비교."""
    src = samples / MP4
    [out] = ok(api, "media_trim", [src], {"segments": [[2.5, 4.0]], "mode": "accurate"})

    def frame(path, at):
        return engines.capture("ffmpeg", [
            "-hide_banner", "-loglevel", "error", "-ss", str(at), "-i", str(path),
            "-frames:v", "1", "-vf", "scale=32:18", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
        ]).stdout

    a, b = frame(src, 2.5), frame(out, 0)
    diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    assert diff < 8, diff


def test_trim_fast_copies_and_warns_by_design(api, samples):
    [out] = ok(api, "media_trim", [samples / MP4], {"segments": [[1.3, 3.7]], "mode": "fast"})
    info = media.probe(out)
    assert info["vcodec"] == "h264"
    # 키프레임(2초 간격) 때문에 앞쪽이 더 붙을 수 있다 — 그래서 '정확하게'가 기본값
    assert 2.3 <= info["duration"] <= 4.5


def test_trim_multiple_segments_each_and_join(api, samples):
    segs = [[0.5, 1.5], [2.0, 3.25]]
    outs = ok(api, "media_trim", [samples / MP3], {"segments": segs, "mode": "accurate", "output": "each"})
    assert sorted(o.name for o in outs) == ["노래 샘플_자르기1.mp3", "노래 샘플_자르기2.mp3"]
    durations = sorted(round(media.probe(o)["duration"], 1) for o in outs)
    assert durations == [1.0, 1.2] or durations == [1.0, 1.3]
    [joined] = ok(api, "media_trim", [samples / MP4], {"segments": segs, "mode": "accurate", "output": "join"})
    assert abs(media.probe(joined)["duration"] - 2.25) <= 0.1
    [fast_joined] = ok(api, "media_trim", [samples / MP4], {"segments": segs, "mode": "fast", "output": "join"})
    assert media.probe(fast_joined)["duration"] > 1.5


def test_trim_needs_segments(api, samples):
    assert failed(api, "media_trim", [samples / MP4], {"segments": []}) == "no_segments"


def test_trim_original_untouched(api, samples):
    src = samples / MP4
    before = src.read_bytes()
    ok(api, "media_trim", [src], {"segments": [[0, 1]]})
    assert src.read_bytes() == before


# ---------- 이어붙이기 ----------

def test_concat_different_sizes_and_missing_audio(api, samples):
    [out] = ok(api, "media_concat", [samples / MP4, samples / MOV, samples / SILENT], {"fit": "pad"})
    info = media.probe(out)
    assert out.name == "가족 여행 🎉_이어붙이기.mp4"
    assert (info["width"], info["height"]) == (640, 360)  # 첫 영상 크기
    assert abs(info["duration"] - 13.0) <= 0.2
    assert info["has_audio"]


def test_concat_crop_mode(api, samples):
    [out] = ok(api, "media_concat", [samples / MOV, samples / MP4], {"fit": "crop"})
    info = media.probe(out)
    assert (info["width"], info["height"]) == (480, 270)
    assert abs(info["duration"] - 10.0) <= 0.2


def test_concat_same_format_is_lossless_copy(api, samples):
    [out] = ok(api, "media_concat", [samples / MP4, samples / MP4])
    assert abs(media.probe(out)["duration"] - 12.0) <= 0.1


def test_concat_audio_and_order(api, samples):
    [out] = ok(api, "media_concat", [samples / WAV, samples / MP3])
    assert out.suffix == ".wav"  # 첫 파일 형식
    assert abs(media.probe(out)["duration"] - 9.0) <= 0.1


def test_concat_errors(api, samples):
    assert failed(api, "media_concat", [samples / MP4]) == "need_two"
    assert failed(api, "media_concat", [samples / MP4, samples / MP3]) == "mixed_media"


# ---------- 형식 변환 ----------

def test_convert_mov_to_mp4_copies(api, samples):
    [out] = ok(api, "media_convert", [samples / MOV], {"format": "mp4"})
    assert out.name == "회의 녹화_변환.mp4"
    info = media.probe(out)
    assert info["vcodec"] == "h264" and info["acodec"] == "aac"
    assert abs(info["duration"] - 4.0) <= 0.1


def test_convert_extract_audio_and_lossless(api, samples):
    outs = ok(api, "media_convert", [samples / MP4, samples / MOV], {"format": "mp3", "quality": "320"})
    assert {o.name for o in outs} == {"가족 여행 🎉_변환.mp3", "회의 녹화_변환.mp3"}
    assert all(media.probe(o)["acodec"] == "mp3" and not media.probe(o)["has_video"] for o in outs)
    [flac] = ok(api, "media_convert", [samples / WAV], {"format": "flac"})
    assert media.probe(flac)["acodec"] == "flac"
    [m4a] = ok(api, "media_convert", [samples / MP3], {"format": "m4a"})
    assert media.probe(m4a)["acodec"] == "aac"
    [wav] = ok(api, "media_convert", [samples / MP3], {"format": "wav"})
    assert media.probe(wav)["acodec"] == "pcm_s16le"


def test_convert_errors(api, samples):
    assert failed(api, "media_convert", [samples / MP3], {"format": "mp4"}) == "need_video"
    assert failed(api, "media_convert", [samples / SILENT], {"format": "mp3"}) == "no_audio"


# ---------- 볼륨 ----------

def test_volume_percent_and_db(api, samples):
    src = samples / WAV
    [louder] = ok(api, "audio_volume", [src], {"unit": "percent", "percent": 300})
    assert louder.name == "목소리 녹음_볼륨.wav"
    assert abs(mean_volume(louder) - mean_volume(src) - 9.54) < 0.6
    [quieter] = ok(api, "audio_volume", [src], {"unit": "db", "db": -6})
    assert abs(mean_volume(quieter) - mean_volume(src) + 6) < 0.6


def test_volume_keeps_video(api, samples):
    [out] = ok(api, "audio_volume", [samples / MP4, samples / MP3], {"percent": 50})[:1]
    info = media.probe(out)
    assert info["has_video"] and info["vcodec"] == "h264"
    assert abs(info["duration"] - 6.0) <= 0.1


def test_volume_limiter_prevents_clipping(api, samples):
    [out] = ok(api, "audio_volume", [samples / MP3], {"unit": "db", "db": 20, "limiter": True})
    o = engines.capture("ffmpeg", ["-hide_banner", "-i", str(out), "-af", "volumedetect", "-f", "null", "-"])
    peak = float(re.search(rb"max_volume: (-?[\d.]+) dB", o.stderr).group(1))
    assert peak <= 0.0


# ---------- 음량 맞추기 ----------

@pytest.mark.parametrize("target,lufs", [("youtube", -14.0), ("broadcast", -23.0)])
def test_loudnorm_hits_target(api, samples, target, lufs):
    outs = ok(api, "audio_loudnorm", [samples / WAV, samples / MP3, samples / MP4], {"target": target})
    assert len(outs) == 3
    for out in outs:
        assert abs(loudness(out) - lufs) < 1.0, out.name
    assert media.probe(next(o for o in outs if o.suffix == ".mp4"))["has_video"]


def test_loudnorm_needs_audio(api, samples):
    assert failed(api, "audio_loudnorm", [samples / SILENT]) == "no_audio"


# ---------- 취소 ----------

def test_cancel_mid_encode_leaves_nothing(api, workdir):
    long = workdir / "긴 영상 🎬.mp4"
    engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=60",
        "-f", "lavfi", "-i", "sine=duration=60", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(long),
    ], timeout=120)
    before = sorted(p.name for p in workdir.iterdir())
    [job] = api.run_tool("media_trim", [str(long)], {"segments": [[0, 60]], "mode": "accurate"})
    deadline = time.time() + 30
    while api._queue.get(job["id"]).progress < 0.05 and time.time() < deadline:
        time.sleep(0.05)
    assert [p for p in workdir.iterdir() if ".mh-partial" in p.name], "변환 중 임시 파일이 있어야 함"
    api.cancel_job(job["id"])
    assert api._queue.wait_all(15)
    assert api._queue.get(job["id"]).state == "canceled"
    assert sorted(p.name for p in workdir.iterdir()) == before


# ---------- 화면용 미리보기 ----------

def test_media_preview_api(api, samples):
    info = api.media_info(str(samples / MP4))
    assert info["has_video"] and abs(info["duration"] - 6) < 0.1
    assert api.media_info(str(samples / "없는 파일.mp4")) is None
    tl = api.media_timeline(str(samples / MP4))
    assert tl["thumbs"].startswith("data:image/jpeg;base64,")
    tl = api.media_timeline(str(samples / MP3))
    assert tl["thumbs"] is None and 100 < len(tl["peaks"]) <= 600 and max(tl["peaks"]) == 1.0 and min(tl["peaks"]) < 0.9


def test_media_server_serves_only_registered_files_with_range(api, samples):
    url = api.media_url(str(samples / MP4))
    assert url.startswith("http://127.0.0.1:")
    req = urllib.request.Request(url, headers={"Range": "bytes=100-199"})
    with urllib.request.urlopen(req) as r:
        assert r.status == 206 and len(r.read()) == 100
        assert r.headers["Content-Range"].endswith(f"/{(samples / MP4).stat().st_size}")
    base = url.rsplit("/", 1)[0]
    for bad in (base + "/nope.mp4", url.replace(api._media.token, "x" * len(api._media.token))):
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(bad)
    assert api.media_url(str(samples / "없음.mp4")) is None
