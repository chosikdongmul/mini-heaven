"""보컬 분리(MR 만들기): core/separate 로 반주를 뽑고, 목소리 = 원래 소리 − 반주."""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np

from app.core import media, separate

CODEC = {"mp3": ["-c:a", "libmp3lame", "-b:a", "320k"], "wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"]}


def _save(ctx, wave: np.ndarray, out: Path, fmt: str) -> None:
    with tempfile.TemporaryDirectory(prefix="mh-sep-") as tmp:
        raw = Path(tmp) / "a.f32"
        np.ascontiguousarray(wave.T, dtype=np.float32).tofile(raw)
        media.run_ffmpeg(ctx, ["-f", "f32le", "-ar", str(separate.RATE), "-ac", "2", "-i", str(raw), *CODEC[fmt], str(out)],
                         wave.shape[1] / separate.RATE, (0.92, 1.0), "sep_saving")


def run(ctx, inputs, options):
    src = Path(inputs[0])
    stems = options.get("stems", "both")
    fmt = options.get("format", "mp3")
    ctx.progress(0.01, "sep_reading")
    mix = separate.decode(src)
    inst, vocals = separate.split(
        mix, accurate=options.get("quality") == "accurate",
        on_progress=lambda f: ctx.progress(0.03 + 0.87 * f, "sep_working"), cancelled=ctx.cancelled)
    # 두 결과를 같은 비율로 줄여 찢어지는 소리(1.0 넘음)를 막는다
    peak = max(float(np.abs(inst).max(initial=0)), float(np.abs(vocals).max(initial=0)), 1e-9)
    gain = min(1.0, 0.98 / peak)
    if stems in ("both", "inst"):
        _save(ctx, inst * gain, ctx.new_output(src, ext=fmt, task="반주"), fmt)
    if stems in ("both", "vocals"):
        _save(ctx, vocals * gain, ctx.new_output(src, ext=fmt, task="목소리"), fmt)
