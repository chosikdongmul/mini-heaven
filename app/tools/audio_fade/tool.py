"""페이드 인·아웃: 처음에 서서히 커지고 끝에 서서히 작아지게. 영상은 화면을 그대로 복사한다."""

from __future__ import annotations

from pathlib import Path

from app.core import media
from app.core.jobs import ToolError


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_audio"]:
        raise ToolError("no_audio")
    duration = info["duration"]
    fade_in = min(float(options.get("fade_in") or 0), duration / 2)
    fade_out = min(float(options.get("fade_out") or 0), duration / 2)
    if fade_in <= 0 and fade_out <= 0:
        raise ToolError("nothing_to_do")
    filters = []
    if fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0:
        filters.append(f"afade=t=out:st={duration - fade_out:.3f}:d={fade_out:.3f}")
    ext = src.suffix.lower()
    args = ["-i", str(src)]
    if info["has_video"]:
        args += ["-map", "0:v:0", "-c:v", "copy"]
    args += ["-map", "0:a:0", "-af", ",".join(filters), *media.audio_encode_args(ext, media.bitrate_for(info))]
    if info["sample_rate"]:
        args += ["-ar", str(info["sample_rate"])]
    out = ctx.new_output(src)
    media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], duration)
