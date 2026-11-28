"""자르기: 구간을 골라 새 파일로. 정확하게(다시 압축) / 빠르게(스트림 복사, 키프레임 단위)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.core import media
from app.core.jobs import ToolError


def _clean(segments, duration):
    result = []
    for start, end in segments:
        start, end = max(0.0, start), min(duration, end) if duration else end
        if end - start >= 0.05:
            result.append((start, end))
    return result


def _maps(info) -> list[str]:
    maps = []
    if info["has_video"]:
        maps += ["-map", "0:v:0"]
    if info["has_audio"]:
        maps += ["-map", "0:a:0"]
    return maps


def _cut_args(src: Path, info, start: float, end: float, fast: bool, out: Path) -> list[str]:
    ext = src.suffix.lower()
    # -i 앞의 -ss: 빠른 탐색. 다시 압축하면 프레임 단위로 정확하고, 복사하면 앞 키프레임부터 시작한다
    args = ["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{end - start:.3f}", *_maps(info)]
    if fast:
        args += ["-c", "copy", "-avoid_negative_ts", "make_zero"]
    else:
        if info["has_video"]:
            args += media.video_encode_args(ext)
        if info["has_audio"]:
            args += media.audio_encode_args(ext, media.bitrate_for(info))
    return [*args, *media.container_args(ext), str(out)]


def _join_accurate(src: Path, info, segments, out: Path) -> list[str]:
    ext = src.suffix.lower()
    parts, labels = [], ""
    for i, (s, e) in enumerate(segments):
        if info["has_video"]:
            parts.append(f"[0:v:0]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}]")
            labels += f"[v{i}]"
        if info["has_audio"]:
            parts.append(f"[0:a:0]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}]")
            labels += f"[a{i}]"
    v, a = int(info["has_video"]), int(info["has_audio"])
    outs = ("[v]" if v else "") + ("[a]" if a else "")
    graph = ";".join(parts) + f";{labels}concat=n={len(segments)}:v={v}:a={a}{outs}"
    args = ["-i", str(src), "-filter_complex", graph]
    if v:
        args += ["-map", "[v]", *media.video_encode_args(ext)]
    if a:
        args += ["-map", "[a]", *media.audio_encode_args(ext, media.bitrate_for(info))]
    return [*args, *media.container_args(ext), str(out)]


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    segments = _clean(options.get("segments") or [], info["duration"])
    if not segments:
        raise ToolError("no_segments")
    fast = options.get("mode") == "fast"
    total = sum(e - s for s, e in segments)

    if len(segments) == 1 or options.get("output") != "join":
        done = 0.0
        for i, (s, e) in enumerate(segments):
            task = "자르기" if len(segments) == 1 else f"자르기{i + 1}"
            out = ctx.new_output(src, task=task)
            span = (done / total, (done + e - s) / total)
            media.run_ffmpeg(ctx, _cut_args(src, info, s, e, fast, out), e - s, span)
            done += e - s
        return

    out = ctx.new_output(src)
    if not fast:
        media.run_ffmpeg(ctx, _join_accurate(src, info, segments, out), total)
        return

    # 빠르게 + 이어서: 구간을 복사해 임시 파일로 만든 뒤 그대로 이어 붙인다
    with tempfile.TemporaryDirectory(prefix="mh-trim-") as tmp:
        pieces, done = [], 0.0
        for i, (s, e) in enumerate(segments):
            piece = Path(tmp) / f"part{i}{src.suffix.lower()}"
            span = (0.9 * done / total, 0.9 * (done + e - s) / total)
            media.run_ffmpeg(ctx, _cut_args(src, info, s, e, True, piece), e - s, span)
            pieces.append(piece)
            done += e - s
        listing = Path(tmp) / "list.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in pieces), encoding="utf-8")
        media.run_ffmpeg(ctx, [
            "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
            *media.container_args(src.suffix), str(out),
        ], total, (0.9, 1.0))
