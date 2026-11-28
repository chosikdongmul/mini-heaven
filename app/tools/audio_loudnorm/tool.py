"""음량 맞추기: EBU R128 loudnorm 두 번 돌리기(1번: 재기, 2번: 잰 값으로 고르게 맞추기)."""

from __future__ import annotations

import json
import math
from pathlib import Path

from app.core import media
from app.core.jobs import ToolError

TARGETS = {"youtube": -14.0, "broadcast": -23.0}
TRUE_PEAK = -1.5
LRA = 11.0


def _measured(lines: list[str]) -> dict:
    text = "\n".join(lines)
    start, end = text.rfind("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ToolError("ffmpeg_failed", "loudnorm 측정값을 읽지 못함")
    return json.loads(text[start:end + 1])


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_audio"]:
        raise ToolError("no_audio")
    target = TARGETS.get(options.get("target"), TARGETS["youtube"])
    base = f"loudnorm=I={target}:TP={TRUE_PEAK}:LRA={LRA}"

    lines = media.run_ffmpeg(ctx, [
        "-i", str(src), "-map", "0:a:0", "-vn", "-af", f"{base}:print_format=json", "-f", "null", "-",
    ], info["duration"], (0.0, 0.5), "loudnorm_measure")
    m = _measured(lines)
    try:
        measured_i = float(m["input_i"])
    except (KeyError, ValueError):
        measured_i = -math.inf
    if not math.isfinite(measured_i) or measured_i < -70:
        raise ToolError("silent")

    second = (
        f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
        f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true:print_format=summary"
    )
    ext = src.suffix.lower()
    args = ["-i", str(src)]
    if info["has_video"]:
        args += ["-map", "0:v:0", "-c:v", "copy"]
    # loudnorm은 내부에서 192kHz로 올리므로 원래 샘플레이트로 돌려놓는다
    args += ["-map", "0:a:0", "-af", second, "-ar", str(info["sample_rate"] or 48000),
             *media.audio_encode_args(ext, media.bitrate_for(info))]
    out = ctx.new_output(src)
    media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], info["duration"], (0.5, 1.0), "loudnorm_apply")
