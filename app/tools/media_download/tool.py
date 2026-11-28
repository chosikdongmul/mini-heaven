"""영상·음원 다운로드: yt-dlp로 받아 임시 폴더에 두었다가, 다 받으면 저장 위치로 옮긴다."""

from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

from app.core import engines, media, ytdlp
from app.core.jobs import ToolError

# 실시간 방송 녹화: 작업 id → '끝내고 저장' 신호(api.live_stop). 취소와 달리 받은 데까지 저장한다.
LIVE_STOPS: dict[str, threading.Event] = {}

ITEM = re.compile(r"^\[download\] Downloading item (\d+) of (\d+)")
MERGE = re.compile(r"^\[(Merger|ExtractAudio|VideoConvertor|FixupM3u8|SubtitlesConvertor|ThumbnailsConvertor)\]")


def download(ctx, url: str, options: dict, extra: list[str] | None = None) -> Path:
    """받은 파일이 든 임시 폴더를 돌려준다. extra는 시험용 추가 인자(앞 몇 초만 받기 등)."""
    outdir = ctx.new_output_dir()
    streams = ytdlp.expected_streams(options)
    state = {"index": 1, "count": 1, "stream": 0}
    lines: list[str] = []

    def report(frac: float, message: str, **params) -> None:
        if not ctx.cancelled:
            ctx.progress(frac, message, **params)

    def on_line(line: str) -> None:
        lines.append(line)
        if len(lines) > 400:
            del lines[:200]
        item = ITEM.match(line)
        if item:  # 재생목록의 다음 영상
            state.update(index=int(item.group(1)), count=int(item.group(2)), stream=0)
        elif line.startswith("[download] Destination:"):  # 영상·소리를 따로 받으면 두 번 나온다
            state["stream"] += 1
        elif MERGE.match(line):
            done = (state["index"] - 1 + 0.97) / state["count"]
            report(done, "dl_converting" if line.startswith("[ExtractAudio]") else "dl_merging")
        else:
            frac, _, _ = ytdlp.parse_progress(line)
            if frac is not None:
                stream = min(max(state["stream"], 1), streams)
                part = ((stream - 1) + frac) / streams * 0.95
                message = "dl_downloading_list" if state["count"] > 1 else "dl_downloading"
                report((state["index"] - 1 + part) / state["count"], message, n=state["index"], total=state["count"])

    report(0.0, "dl_starting")
    code = ctx.run_engine("yt-dlp", ytdlp.download_args(url, options, str(outdir), extra), on_line=on_line)
    if code != 0 or not any(p.is_file() for p in outdir.rglob("*")):
        text = "\n".join(lines)
        err, updatable = ytdlp.classify(text)
        raise ToolError(err, ytdlp.error_lines(lines), update_retry=updatable)
    # 다 받았는데 조각 파일(.part)이 남았다면 실패로 본다
    leftovers = [p for p in outdir.rglob("*") if p.suffix in (".part", ".ytdl")]
    if leftovers:
        raise ToolError("dl_failed", "unfinished: " + ", ".join(p.name for p in leftovers), update_retry=True)
    return outdir


def to_h264(ctx, folder: Path) -> None:
    """H.264가 아닌 영상을 다시 압축한다(받은 파일만, 같은 임시 폴더 안에서)."""
    videos = [p for p in folder.rglob("*.mp4")]
    for i, video in enumerate(videos):
        info = media.probe(video)
        if not info["has_video"] or info["vcodec"] == "h264":
            continue
        tmp = video.with_name(video.stem + ".h264.mp4")
        args = ["-i", str(video), "-map", "0:v:0", *media.video_encode_args(".mp4")]
        if info["has_audio"]:
            args += ["-map", "0:a:0", "-c:a", "copy"]
        media.run_ffmpeg(ctx, [*args, *media.container_args(".mp4"), str(tmp)], info["duration"],
                         (0.5 + 0.5 * i / len(videos), 0.5 + 0.5 * (i + 1) / len(videos)), "dl_recoding")
        os.replace(tmp, video)


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def _finish_part(ctx, part: Path, options: dict) -> Path:
    """끊어서 남은 조각(.part, 속은 MPEG-TS)을 다시 압축 없이 MP4로. 소리만이면 MP3·M4A로."""
    fmt = options.get("format", "mp4")
    name = re.sub(r"(\.[A-Za-z0-9]+)?\.part$", "", part.name)
    info = media.probe(part)
    if fmt in ytdlp.AUDIO_FORMATS:
        out = part.with_name(f"{name}.{fmt}")
        codec = ["-c:a", "copy"] if fmt == "m4a" and info["acodec"] == "aac" else media.audio_encode_args(f".{fmt}", f"{options.get('audio_quality', '192')}k")
        args = ["-i", str(part), "-vn", "-map", "0:a:0", *codec]
    else:
        out = part.with_name(f"{name}.mp4")
        args = ["-i", str(part), "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy"]
    media.run_ffmpeg(ctx, [*args, *media.container_args(out.suffix), str(out)], info["duration"], (0.97, 1.0), "dl_live_saving")
    part.unlink(missing_ok=True)
    return out


def record_live(ctx, url: str, options: dict) -> None:
    """실시간 방송을 지금부터 녹화. '끝내고 저장'·정한 길이·방송 끝 중 먼저 오는 때까지. 취소하면 버린다."""
    outdir = ctx.new_output_dir()
    stop = LIVE_STOPS[ctx.job_id] = threading.Event()
    kill = threading.Event()
    limit = int(options.get("live_minutes") or 0) * 60
    started = time.time()

    def watch() -> None:
        while not kill.is_set():
            elapsed = time.time() - started
            if limit and elapsed >= limit:
                stop.set()
            if ctx.cancelled or stop.is_set():
                kill.set()
                return
            mb = sum(p.stat().st_size for p in outdir.rglob("*") if p.is_file()) / 1024 / 1024
            ctx.progress(min(0.95, elapsed / limit) if limit else 0.0, "dl_live", time=_clock(elapsed), mb=round(mb, 1))
            time.sleep(1)

    lines: list[str] = []
    threading.Thread(target=watch, daemon=True, name="live-watch").start()
    code = None
    try:
        code = engines.run("yt-dlp", ytdlp.live_args(url, options, str(outdir)), cancel=kill,
                           on_line=lambda line: (lines.append(line), len(lines) > 400 and lines.__delitem__(slice(0, 200))))
    except engines.Cancelled:
        if ctx.cancelled:
            raise
    finally:
        kill.set()
        LIVE_STOPS.pop(ctx.job_id, None)
    if ctx.cancelled:
        raise engines.Cancelled()
    parts = [p for p in outdir.rglob("*.part") if p.stat().st_size > 0]
    for p in outdir.rglob("*"):  # 다 못 받은 작은 찌꺼기(.ytdl 등)는 버린다
        if p.is_file() and p not in parts and p.suffix in (".ytdl", ".part"):
            p.unlink(missing_ok=True)
    for part in parts:
        for _ in range(20):  # 막 끝난 엔진이 파일을 늦게 놓아줄 수 있다
            try:
                _finish_part(ctx, part, options)
                break
            except PermissionError:
                time.sleep(0.2)
    if not any(p.is_file() for p in outdir.rglob("*")):
        text = "\n".join(lines)
        err, updatable = ytdlp.classify(text) if code not in (None, 0) else ("dl_live_empty", False)
        raise ToolError(err, ytdlp.error_lines(lines), update_retry=updatable)
    ctx.note("dl_live_saved", time=_clock(time.time() - started))


def run(ctx, inputs, options):
    url = ytdlp.first_url(options.get("url"))
    if not url:
        raise ToolError("no_url")
    if options.get("live"):
        record_live(ctx, url, options)
        return
    folder = download(ctx, url, options)
    if options.get("format", "mp4") == "mp4" and options.get("h264"):
        to_h264(ctx, folder)
