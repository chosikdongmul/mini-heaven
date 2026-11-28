"""영상·소리 도구가 함께 쓰는 FFmpeg 도우미: 정보 읽기, 진행률 붙여 실행하기, 코덱 고르기, 미리보기."""

from __future__ import annotations

import array
import base64
import collections
import json
import os
import re
from pathlib import Path
from typing import Any

from . import engines
from .jobs import JobContext, ToolError

# ---------- 정보 읽기 ----------


def probe(path: str | os.PathLike) -> dict[str, Any]:
    """ffprobe로 길이·영상·소리 정보를 읽는다. 미디어가 아니면 ToolError("not_media")."""
    out = engines.capture("ffprobe", [
        "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path),
    ], timeout=60)
    try:
        data = json.loads(out.stdout or b"{}")
    except ValueError:
        data = {}
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if out.returncode != 0 or (video is None and audio is None):
        raise ToolError("not_media", (out.stderr or b"").decode("utf-8", "replace")[-500:], name=Path(path).name)

    def num(value, cast=float):
        try:
            return cast(value)
        except (TypeError, ValueError):
            return None

    duration = num(fmt.get("duration")) or num((video or {}).get("duration")) or num((audio or {}).get("duration")) or 0.0
    fps = None
    if video and video.get("avg_frame_rate") not in (None, "0/0"):
        n, _, d = video["avg_frame_rate"].partition("/")
        fps = num(n) / num(d) if num(d) else None
    return {
        "duration": duration,
        "format": fmt.get("format_name", ""),
        "has_video": video is not None,
        "has_audio": audio is not None,
        "width": num((video or {}).get("width"), int),
        "height": num((video or {}).get("height"), int),
        "fps": fps,
        "vcodec": (video or {}).get("codec_name"),
        "pix_fmt": (video or {}).get("pix_fmt"),
        "acodec": (audio or {}).get("codec_name"),
        "sample_rate": num((audio or {}).get("sample_rate"), int),
        "channels": num((audio or {}).get("channels"), int),
        "audio_bitrate": num((audio or {}).get("bit_rate"), int),
    }


# ---------- 실행 ----------

_TIME = re.compile(r"^out_time_(?:us|ms)=(\d+)")


def run_ffmpeg(
    ctx: JobContext,
    args: list[str],
    duration: float,
    span: tuple[float, float] = (0.0, 1.0),
    message: str | None = None,
) -> list[str]:
    """FFmpeg를 실행하고 처리한 시간으로 진행률을 낸다. 실패하면 마지막 출력과 함께 ToolError."""
    tail: collections.deque[str] = collections.deque(maxlen=25)
    lines: list[str] = []
    lo, hi = span

    def on_line(line: str) -> None:
        lines.append(line)
        m = _TIME.match(line)
        if m:
            if duration > 0 and not ctx.cancelled:
                done = min(1.0, int(m.group(1)) / 1_000_000 / duration)
                ctx.progress(lo + (hi - lo) * done, message)
        elif "=" not in line or " " in line.split("=", 1)[0]:
            tail.append(line)

    code = ctx.run_engine("ffmpeg", [
        "-hide_banner", "-nostdin", "-y", "-nostats", "-progress", "pipe:1", *args,
    ], on_line=on_line)
    if code != 0:
        raise ToolError("ffmpeg_failed", "\n".join(tail))
    if not ctx.cancelled:
        ctx.progress(hi, message)
    return lines


# ---------- 코덱 ----------

AUDIO_EXTS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma"}

# 이 그릇(확장자)에 그대로 복사해 넣어도 되는 코덱
COPY_OK: dict[str, dict[str, set[str] | None]] = {
    ".mp4": {"video": {"h264", "hevc", "av1", "mpeg4"}, "audio": {"aac", "mp3", "alac", "ac3", "eac3", "opus", "flac"}},
    ".m4v": {"video": {"h264", "hevc", "mpeg4"}, "audio": {"aac", "alac", "ac3"}},
    ".mov": {"video": {"h264", "hevc", "prores", "mpeg4", "mjpeg"}, "audio": {"aac", "alac", "mp3", "pcm_s16le", "pcm_s24le"}},
    ".mkv": {"video": None, "audio": None},  # None = 무엇이든
    ".webm": {"video": {"vp8", "vp9", "av1"}, "audio": {"opus", "vorbis"}},
    ".avi": {"video": {"h264", "mpeg4", "mjpeg", "msmpeg4v3"}, "audio": {"mp3", "ac3", "pcm_s16le"}},
    ".mp3": {"video": set(), "audio": {"mp3"}},
    ".m4a": {"video": set(), "audio": {"aac", "alac"}},
    ".aac": {"video": set(), "audio": {"aac"}},
    ".wav": {"video": set(), "audio": {"pcm_s16le", "pcm_s24le", "pcm_f32le"}},
    ".flac": {"video": set(), "audio": {"flac"}},
    ".ogg": {"video": set(), "audio": {"vorbis", "opus"}},
    ".opus": {"video": set(), "audio": {"opus"}},
}


def can_copy(ext: str, kind: str, codec: str | None) -> bool:
    allowed = COPY_OK.get(ext.lower(), {}).get(kind, set())
    return codec is not None and (allowed is None or codec in allowed)


def bitrate_for(info: dict[str, Any], wanted_kbps: int | None = None) -> str:
    if wanted_kbps:
        return f"{wanted_kbps}k"
    src = info.get("audio_bitrate")
    kbps = 192 if not src else max(128, min(320, round(src / 1000 / 32) * 32))
    return f"{kbps}k"


def audio_encode_args(ext: str, bitrate: str = "192k") -> list[str]:
    ext = ext.lower()
    if ext == ".mp3" or ext == ".avi":
        return ["-c:a", "libmp3lame", "-b:a", bitrate]
    if ext == ".wav":
        return ["-c:a", "pcm_s16le"]
    if ext == ".flac":
        return ["-c:a", "flac"]
    if ext == ".ogg":
        return ["-c:a", "libvorbis", "-b:a", bitrate]
    if ext in (".opus", ".webm"):
        return ["-c:a", "libopus", "-b:a", bitrate]
    if ext == ".wma":
        return ["-c:a", "wmav2", "-b:a", bitrate]
    return ["-c:a", "aac", "-b:a", bitrate]


def video_encode_args(ext: str) -> list[str]:
    ext = ext.lower()
    if ext == ".webm":
        return ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "4"]
    args = ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p"]
    return args


def container_args(ext: str) -> list[str]:
    # 웹·휴대폰에서 바로 재생되게 앞부분에 색인을 둔다
    return ["-movflags", "+faststart"] if ext.lower() in (".mp4", ".m4v", ".mov", ".m4a") else []


# ---------- 미리보기 (화면용) ----------


def thumbnails(path: str, info: dict[str, Any], count: int = 12, height: int = 64) -> str | None:
    """타임라인용 썸네일 띠 한 장(JPEG data URL)."""
    if not info["has_video"] or info["duration"] <= 0:
        return None
    rate = count / info["duration"]
    out = engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-i", path, "-an",
        "-vf", f"fps={rate:.6f}:start_time=0,scale=-2:{height},tile={count}x1",
        "-frames:v", "1", "-q:v", "5", "-f", "image2", "-c:v", "mjpeg", "pipe:1",
    ], timeout=120)
    if out.returncode != 0 or not out.stdout:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(out.stdout).decode("ascii")


def peaks(path: str, info: dict[str, Any], buckets: int = 600) -> list[float]:
    """파형: 구간마다 가장 큰 소리(0~1)."""
    if not info["has_audio"] or info["duration"] <= 0:
        return []
    rate = 4000 if info["duration"] < 600 else 400
    out = engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(rate),
        "-f", "s16le", "-c:a", "pcm_s16le", "pipe:1",
    ], timeout=300)
    samples = array.array("h")
    samples.frombytes(out.stdout[: len(out.stdout) // 2 * 2])
    if not samples:
        return []
    size = max(1, len(samples) // buckets)
    raw = []
    for i in range(0, len(samples), size):
        chunk = samples[i:i + size]
        raw.append(max(max(chunk), -min(chunk)))
    # 작게 녹음된 파일도 모양이 보이게 가장 큰 소리를 1로 맞춘다
    top = max(raw) or 1
    return [round(v / top, 3) for v in raw[:buckets]]
