"""회전·좌우 뒤집기·배속·세로(9:16)/정사각형 크롭을 한 번에."""

from __future__ import annotations

from pathlib import Path

from app.core import media
from app.core.jobs import ToolError

ROTATE = {"90": ["transpose=1"], "270": ["transpose=2"], "180": ["hflip", "vflip"]}
CROP = {"9:16": "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)'", "1:1": "crop='min(iw,ih)':'min(iw,ih)'"}


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_video"]:
        raise ToolError("need_video")
    speed = float(options.get("speed") or 1)
    vf = list(ROTATE.get(str(options.get("rotate", "0")), []))
    if options.get("flip"):
        vf.append("hflip")
    if options.get("crop", "none") in CROP:
        vf.append(CROP[options["crop"]])  # 돌린 뒤의 화면 기준으로 가운데를 자른다
    if speed != 1:
        vf.append(f"setpts=PTS/{speed}")
    if not vf:
        raise ToolError("nothing_to_do")
    vf.append("format=yuv420p")

    ext = src.suffix.lower() if src.suffix.lower() in (".mp4", ".mov", ".mkv", ".m4v") else ".mp4"
    args = ["-i", str(src), "-map", "0:v:0", "-vf", ",".join(vf), *media.video_encode_args(ext)]
    if info["has_audio"]:
        args += ["-map", "0:a:0"]
        if speed != 1:
            args += ["-af", f"atempo={speed}", *media.audio_encode_args(ext, media.bitrate_for(info))]
        else:
            args += ["-c:a", "copy"] if media.can_copy(ext, "audio", info["acodec"]) else media.audio_encode_args(ext)
    out = ctx.new_output(src, ext=ext)
    media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], info["duration"] / speed)
