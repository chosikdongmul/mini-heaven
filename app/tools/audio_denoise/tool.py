"""잡음 제거: FFmpeg afftdn(주파수 영역 잡음 줄이기). 세기에 따라 줄이는 양을 바꾸고, 강하게는 낮은 웅웅거림도 깎는다."""

from __future__ import annotations

from pathlib import Path

from app.core import media
from app.core.jobs import ToolError

FILTERS = {
    "light": "afftdn=nr=8:nf=-40:tn=1",
    "medium": "afftdn=nr=14:nf=-35:tn=1",
    "strong": "highpass=f=70,afftdn=nr=24:nf=-30:tn=1",
}


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_audio"]:
        raise ToolError("no_audio")
    ext = src.suffix.lower()
    args = ["-i", str(src)]
    if info["has_video"]:
        args += ["-map", "0:v:0", "-c:v", "copy"]
    args += ["-map", "0:a:0", "-af", FILTERS.get(options.get("strength"), FILTERS["medium"]),
             *media.audio_encode_args(ext, media.bitrate_for(info))]
    if info["sample_rate"]:
        args += ["-ar", str(info["sample_rate"])]
    out = ctx.new_output(src)
    media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], info["duration"])
