"""볼륨 조절: 소리만 다시 압축하고 영상은 그대로 복사한다."""

from __future__ import annotations

import math
from pathlib import Path

from app.core import media
from app.core.jobs import ToolError


def gain_db(options) -> float:
    if options.get("unit") == "db":
        return float(options.get("db", 0))
    percent = float(options.get("percent", 100))
    return -120.0 if percent <= 0 else 20 * math.log10(percent / 100)


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_audio"]:
        raise ToolError("no_audio")
    ext = src.suffix.lower()
    db = gain_db(options)
    filters = [f"volume={db:.2f}dB"]
    if options.get("limiter", True) and db > 0:
        # 커진 소리가 최댓값을 넘어 찢어지지 않게 살짝 눌러 준다
        filters.append("alimiter=limit=0.97:level=false")
    args = ["-i", str(src)]
    if info["has_video"]:
        args += ["-map", "0:v:0", "-c:v", "copy"]
    args += ["-map", "0:a:0", "-af", ",".join(filters), *media.audio_encode_args(ext, media.bitrate_for(info))]
    if info["sample_rate"]:
        args += ["-ar", str(info["sample_rate"])]
    out = ctx.new_output(src)
    media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], info["duration"])
