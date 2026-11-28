"""영상 용량 줄이기: 목표 용량에 맞춰 영상 비트레이트를 계산하고 H.264 2-pass로 다시 압축한다."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.core import files, media
from app.core.jobs import ToolError

TARGETS_MB = {"kakao": 100, "mail": 25}
AUDIO_KBPS = 96
SAFETY = 0.93  # 그릇(MP4) 머리말과 비트레이트 흔들림 몫
MIN_VIDEO_KBPS = 120


def _auto_height(video_kbps: float, height: int) -> int:
    """비트레이트가 낮으면 화면을 줄여야 덜 뭉개진다."""
    for limit, h in ((2500, 1080), (1200, 720), (600, 480), (0, 360)):
        if video_kbps >= limit:
            return min(height, h)
    return min(height, 360)


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_video"]:
        raise ToolError("need_video")
    target_mb = float(options.get("size_mb") or 50) if options.get("target") == "custom" else TARGETS_MB[options.get("target", "mail")]
    target_bytes = target_mb * 1024 * 1024
    if src.stat().st_size <= target_bytes:
        raise ToolError("already_small", "", mb=round(target_mb))
    duration = max(info["duration"], 0.1)
    audio_kbps = AUDIO_KBPS if info["has_audio"] else 0
    video_kbps = target_bytes * 8 * SAFETY / duration / 1000 - audio_kbps
    if video_kbps < MIN_VIDEO_KBPS:
        raise ToolError("too_small_target", "", kb=round(target_mb * 1024))

    height = info["height"] or 720
    resolution = options.get("resolution", "auto")
    new_height = _auto_height(video_kbps, height) if resolution == "auto" else height if resolution == "keep" else min(height, int(resolution))
    vf = [f"scale=-2:{new_height}"] if new_height < height else []

    out = ctx.new_output(src, ext=".mp4")
    common = ["-map", "0:v:0", "-c:v", "libx264", "-preset", "medium", "-b:v", f"{int(video_kbps)}k",
              "-maxrate", f"{int(video_kbps * 1.5)}k", "-bufsize", f"{int(video_kbps * 2)}k", "-pix_fmt", "yuv420p"]
    if vf:
        common += ["-vf", ",".join(vf)]
    with tempfile.TemporaryDirectory(prefix="mh-2pass-") as tmp:
        log = str(Path(files.short_path(tmp)) / "pass")  # x264 통계 파일은 한글 경로를 못 연다
        media.run_ffmpeg(ctx, ["-i", str(src), *common, "-pass", "1", "-passlogfile", log, "-an", "-f", "null", "NUL"],
                         duration, (0.0, 0.5), "compress_pass1")
        audio = ["-map", "0:a:0", "-c:a", "aac", "-b:a", f"{audio_kbps}k"] if audio_kbps else []
        media.run_ffmpeg(ctx, ["-i", str(src), *common, "-pass", "2", "-passlogfile", log, *audio,
                               *media.container_args(".mp4"), str(out)], duration, (0.5, 1.0), "compress_pass2")
