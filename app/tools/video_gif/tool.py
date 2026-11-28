"""GIF 만들기(팔레트를 만들어 써서 색이 덜 뭉개짐) / 일정 간격 장면 사진 뽑기."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.core import media
from app.core.jobs import ToolError


def _gif(ctx, src: Path, info, options) -> None:
    start = float(options.get("start") or 0)
    if start >= info["duration"]:
        raise ToolError("bad_time", "", sec=round(info["duration"], 1))
    length = min(float(options.get("length") or 5), info["duration"] - start)
    width, fps = int(options.get("width") or 480), int(options.get("fps") or 12)
    base = f"fps={fps},scale={width}:-1:flags=lanczos"
    graph = f"[0:v]{base},split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"
    out = ctx.new_output(src, ext=".gif")
    media.run_ffmpeg(ctx, ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src),
                           "-filter_complex", graph, "-loop", "0", str(out)], length)


def _frames(ctx, src: Path, info, options) -> None:
    interval = float(options.get("interval") or 5)
    count = int(info["duration"] // interval) + 1
    if count > 2000:
        raise ToolError("too_many_frames", "", count=count)
    with tempfile.TemporaryDirectory(prefix="mh-frames-") as tmp:
        pattern = str(Path(tmp) / "%05d.jpg")
        media.run_ffmpeg(ctx, ["-i", str(src), "-vf", f"fps=1/{interval}", "-q:v", "3", pattern], info["duration"], (0, 0.95))
        shots = sorted(Path(tmp).glob("*.jpg"))
        for i, shot in enumerate(shots):
            seconds = int(i * interval)
            label = f"장면_{seconds // 60:02d}분{seconds % 60:02d}초"
            shot.replace(ctx.new_output(src, ext=".jpg", task=label))


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    if not info["has_video"]:
        raise ToolError("need_video")
    (_frames if options.get("mode") == "frames" else _gif)(ctx, src, info, options)
