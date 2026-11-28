"""이어붙이기: 형식이 모두 같으면 화질 그대로 복사해서, 다르면 첫 번째 파일에 맞춰 다시 압축해서 잇는다."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.core import media
from app.core.jobs import ToolError

VIDEO_OUT = {".mp4", ".mov", ".mkv", ".m4v"}


def _same(infos, exts) -> bool:
    first = infos[0]
    keys = ("has_video", "has_audio", "vcodec", "width", "height", "pix_fmt", "acodec", "sample_rate", "channels")
    if len(set(exts)) != 1:
        return False
    for info in infos[1:]:
        if any(info[k] != first[k] for k in keys):
            return False
        if first["fps"] and info["fps"] and abs(first["fps"] - info["fps"]) > 0.01:
            return False
    return True


def _even(n: int) -> int:
    return n - n % 2


def _video_graph(infos, fit: str, silence_index: dict[int, int]):
    first = infos[0]
    w, h = _even(first["width"]), _even(first["height"])
    fps = first["fps"] or 30
    if fit == "crop":
        scale = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    else:
        scale = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    with_audio = any(i["has_audio"] for i in infos)
    parts, labels = [], ""
    for i, info in enumerate(infos):
        parts.append(f"[{i}:v:0]{scale},setsar=1,fps={fps:.5f},format=yuv420p[v{i}]")
        labels += f"[v{i}]"
        if with_audio:
            src = f"{i}:a:0" if info["has_audio"] else f"{silence_index[i]}:a:0"
            parts.append(f"[{src}]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
            labels += f"[a{i}]"
    a = int(with_audio)
    graph = ";".join(parts) + f";{labels}concat=n={len(infos)}:v=1:a={a}[v]" + ("[a]" if a else "")
    return graph, with_audio


def run(ctx, inputs, options):
    if len(inputs) < 2:
        raise ToolError("need_two")
    srcs = [Path(p) for p in inputs]
    infos = [media.probe(p) for p in srcs]
    total = sum(i["duration"] for i in infos)
    exts = [p.suffix.lower() for p in srcs]
    any_video = any(i["has_video"] for i in infos)
    if any_video and not all(i["has_video"] for i in infos):
        raise ToolError("mixed_media")

    if _same(infos, exts):
        out = ctx.new_output(srcs[0])
        with tempfile.TemporaryDirectory(prefix="mh-concat-") as tmp:
            listing = Path(tmp) / "list.txt"
            listing.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in srcs), encoding="utf-8")
            media.run_ffmpeg(ctx, [
                "-f", "concat", "-safe", "0", "-i", str(listing),
                "-map", "0:v?", "-map", "0:a?", "-c", "copy", *media.container_args(exts[0]), str(out),
            ], total)
        return

    if any_video:
        ext = exts[0] if exts[0] in VIDEO_OUT else ".mp4"
        args: list[str] = []
        for p in srcs:
            args += ["-i", str(p)]
        # 소리 없는 영상 자리에는 같은 길이의 무음을 넣는다
        silence_index, extra = {}, len(srcs)
        if any(i["has_audio"] for i in infos):
            for i, info in enumerate(infos):
                if not info["has_audio"]:
                    args += ["-f", "lavfi", "-t", f"{info['duration']:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
                    silence_index[i] = extra
                    extra += 1
        graph, with_audio = _video_graph(infos, options.get("fit", "pad"), silence_index)
        args += ["-filter_complex", graph, "-map", "[v]", *media.video_encode_args(ext)]
        if with_audio:
            args += ["-map", "[a]", *media.audio_encode_args(ext, "192k")]
        out = ctx.new_output(srcs[0], ext=ext)
        media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], total)
        return

    # 소리끼리: 첫 파일의 형식으로
    ext = exts[0]
    first = infos[0]
    rate = first["sample_rate"] or 44100
    layout = "mono" if first["channels"] == 1 else "stereo"
    args = []
    for p in srcs:
        args += ["-i", str(p)]
    parts = [f"[{i}:a:0]aresample={rate},aformat=sample_fmts=fltp:channel_layouts={layout}[a{i}]" for i in range(len(srcs))]
    graph = ";".join(parts) + ";" + "".join(f"[a{i}]" for i in range(len(srcs))) + f"concat=n={len(srcs)}:v=0:a=1[a]"
    out = ctx.new_output(srcs[0])
    media.run_ffmpeg(ctx, [
        *args, "-filter_complex", graph, "-map", "[a]",
        *media.audio_encode_args(ext, media.bitrate_for(first)), *media.container_args(ext), str(out),
    ], total)
