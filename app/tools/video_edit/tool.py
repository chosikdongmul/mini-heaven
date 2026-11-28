"""영상 편집: 구간 자르기·회전·뒤집기·화면 비율·배속·페이드·소리(보컬 분리·잡음 제거·볼륨)·용량 맞추기를 한 번에.

화질이 여러 번 깎이지 않게 모든 편집을 FFmpeg 필터 하나로 엮어 마지막에 한 번만 압축한다.
- 구간은 구간마다 입력을 따로 열어(-ss/-t, 빠른 탐색) concat 으로 잇는다.
- 보컬 분리는 고른 구간의 소리만 AI로 나눈 뒤, 그 소리를 두 번째 입력으로 넣는다.
- 화면을 안 바꾸면(소리만 바꿈) 영상은 그대로 복사한다.
- 목표 용량을 고르면 H.264 2-pass 로 그 용량 안에 맞춘다.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np

from app.core import files, media
from app.core.jobs import ToolError

ROTATE = {"90": ["transpose=1"], "270": ["transpose=2"], "180": ["hflip", "vflip"]}


def _even(expr: str) -> str:
    return f"trunc(({expr})/2)*2"  # H.264(yuv420p)는 가로세로가 짝수여야 한다


CROP = {
    "16:9": f"crop=w='{_even('min(iw,ih*16/9)')}':h='{_even('min(ih,iw*9/16)')}'",
    "9:16": f"crop=w='{_even('min(iw,ih*9/16)')}':h='{_even('min(ih,iw*16/9)')}'",
    "1:1": f"crop=w='{_even('min(iw,ih)')}':h='{_even('min(iw,ih)')}'",
    "4:5": f"crop=w='{_even('min(iw,ih*4/5)')}':h='{_even('min(ih,iw*5/4)')}'",
}
DENOISE = {
    "light": ["afftdn=nr=8:nf=-40:tn=1"],
    "medium": ["afftdn=nr=14:nf=-35:tn=1"],
    "strong": ["highpass=f=70", "afftdn=nr=24:nf=-30:tn=1"],
}
TARGETS_MB = {"kakao": 100, "mail": 25}
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".m4v")
SIZE_AUDIO_KBPS = 96
SAFETY = 0.93  # 그릇(MP4) 머리말과 비트레이트 흔들림 몫
MIN_VIDEO_KBPS = 120
MAX_VIDEO_KBPS = 12000


def needed_engines(options) -> list[str]:
    """보컬 분리를 고를 때만 AI 모델이 필요하다."""
    return ["ffmpeg", "model_mdx"] if options.get("audio_mode") in ("inst", "vocals") else ["ffmpeg"]


def scale_short_side(limit: int) -> str:
    """짧은 쪽이 limit 보다 크면 줄인다(가로 영상은 높이, 세로 영상은 너비). 돌리고 자른 뒤 크기 기준."""
    w = _even(f"if(gt(iw,ih),iw*min(1,{limit}/ih),min(iw,{limit}))")
    h = _even(f"if(gt(iw,ih),min(ih,{limit}),ih*min(1,{limit}/iw))")
    return f"scale=w='{w}':h='{h}'"


def _auto_short_side(video_kbps: float) -> int:
    """비트레이트가 낮으면 화면을 줄여야 덜 뭉개진다."""
    for limit, side in ((2500, 1080), (1200, 720), (600, 480)):
        if video_kbps >= limit:
            return side
    return 360


def clean_segments(segments, duration: float) -> list[tuple[float, float]]:
    result = []
    for start, end in segments or []:
        start, end = max(0.0, float(start)), min(duration, float(end)) if duration else float(end)
        if end - start >= 0.05:
            result.append((start, end))
    return result if segments else [(0.0, duration)]


def plan(info: dict, options: dict) -> dict:
    """무엇을 바꿀지 정리한다(파일은 안 건드림). 시험하기 쉽게 따로 뺐다."""
    duration = info["duration"]
    segments = clean_segments(options.get("segments"), duration)
    if not segments:
        raise ToolError("no_segments")
    whole = len(segments) == 1 and segments[0][0] <= 0.05 and segments[0][1] >= duration - 0.05
    has_v, has_a = info["has_video"], info["has_audio"]
    speed = float(options.get("speed") or 1)
    out_dur = sum(e - s for s, e in segments) / speed
    fade_in = min(float(options.get("fade_in") or 0), out_dur / 2)
    fade_out = min(float(options.get("fade_out") or 0), out_dur / 2)
    audio_mode = options.get("audio_mode", "keep") if has_a else "keep"

    vf: list[str] = []
    size = "keep"
    video_kbps = 0.0
    if has_v:
        vf += ROTATE.get(str(options.get("rotate", "0")), [])
        if options.get("flip"):
            vf.append("hflip")
        if options.get("crop", "none") in CROP:
            vf.append(CROP[options["crop"]])  # 돌린 뒤의 화면 기준으로 가운데를 자른다
        size = options.get("size", "keep")
        resolution = str(options.get("resolution", "auto"))
        if size != "keep":
            target_mb = float(options.get("size_mb") or 50) if size == "custom" else TARGETS_MB.get(size, 25)
            audio_kbps = SIZE_AUDIO_KBPS if has_a and audio_mode != "mute" else 0
            video_kbps = target_mb * 1024 * 1024 * 8 * SAFETY / max(out_dur, 0.1) / 1000 - audio_kbps
            if video_kbps < MIN_VIDEO_KBPS:
                raise ToolError("too_small_target", "", kb=round(target_mb * 1024))
            video_kbps = min(video_kbps, MAX_VIDEO_KBPS)
            if resolution == "auto":
                vf.append(scale_short_side(_auto_short_side(video_kbps)))
        if resolution.isdigit():
            vf.append(scale_short_side(int(resolution)))
        if speed != 1:
            vf.append(f"setpts=PTS/{speed}")
        if fade_in > 0:
            vf.append(f"fade=t=in:st=0:d={fade_in:.3f}")
        if fade_out > 0:
            vf.append(f"fade=t=out:st={out_dur - fade_out:.3f}:d={fade_out:.3f}")

    af: list[str] = []
    if has_a and audio_mode != "mute":
        if speed != 1:
            af.append(f"atempo={speed}")
        af += DENOISE.get(options.get("denoise", "off"), [])
        percent = float(options.get("volume", 100))
        if percent != 100:
            af.append(f"volume={percent / 100:.3f}")
            if percent > 100:
                af.append("alimiter=limit=0.97:level=false")  # 커진 소리가 찢어지지 않게
        if fade_in > 0:
            af.append(f"afade=t=in:st=0:d={fade_in:.3f}")
        if fade_out > 0:
            af.append(f"afade=t=out:st={out_dur - fade_out:.3f}:d={fade_out:.3f}")

    video_changed = has_v and (not whole or bool(vf) or size != "keep")
    audio_changed = has_a and (not whole or bool(af) or audio_mode != "keep")
    if not video_changed and not audio_changed:
        raise ToolError("nothing_to_do")
    return {
        "segments": segments, "whole": whole, "out_dur": out_dur, "vf": vf, "af": af,
        "audio_mode": audio_mode, "size": size, "video_kbps": video_kbps,
        "video_changed": video_changed, "audio_changed": audio_changed,
    }


def build_args(src: Path, info: dict, p: dict, ext: str, sep_input: list[str] | None) -> dict:
    """FFmpeg 인자 조각들: inputs, 필터(graph_v·graph_a), 연결(video·audio). 영상 압축 설정과 출력 파일은 부르는 쪽이 붙인다.
    화면 필터와 소리 필터를 따로 두는 까닭: 2-pass 첫 번째는 소리 없이 돌리는데, 안 쓰는 필터 출구가 있으면 FFmpeg가 멈춘다."""
    has_v = info["has_video"]
    audio_src = None if not info["has_audio"] or p["audio_mode"] == "mute" else "sep" if sep_input else "src"
    segments = p["segments"]
    if p["whole"]:
        inputs = ["-i", str(src)]
        n = 1
    else:
        inputs = []
        for s, e in segments:  # -i 앞의 -ss: 빠르게 찾아가고, 다시 압축하니 프레임 단위로 정확하다
            inputs += ["-ss", f"{s:.3f}", "-t", f"{e - s:.3f}", "-i", str(src)]
        n = len(segments)
    if sep_input:
        inputs += sep_input

    graph_v: list[str] = []
    graph_a: list[str] = []
    v_label = "[0:v:0]" if has_v else None
    a_label = "[0:a:0]" if audio_src == "src" else None
    if n > 1:
        need_v, need_a = has_v and p["video_changed"], audio_src == "src"
        # 화면과 소리를 따로 잇는다(구간마다 -t 로 같이 잘렸으니 어긋나지 않는다)
        if need_v:
            graph_v.append("".join(f"[{i}:v:0]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vc]")
        if need_a:
            graph_a.append("".join(f"[{i}:a:0]" for i in range(n)) + f"concat=n={n}:v=0:a=1[ac]")
        v_label = "[vc]" if need_v else v_label
        a_label = "[ac]" if need_a else a_label
    if audio_src == "sep":
        a_label = f"[{n}:a:0]"

    video_maps: list[str] = []
    if has_v:
        if p["video_changed"]:
            graph_v.append(f"{v_label}{','.join([*p['vf'], 'format=yuv420p'])}[vout]")
            video_maps = ["-map", "[vout]"]
        else:
            video_maps = ["-map", "0:v:0", "-c:v", "copy"]
    audio_maps: list[str] = []
    if audio_src:
        chain = list(p["af"]) or ["anull"]
        if info["sample_rate"]:
            chain.append(f"aresample={info['sample_rate']}")
        graph_a.append(f"{a_label}{','.join(chain)}[aout]")
        if p["size"] != "keep":
            audio_maps = ["-map", "[aout]", "-c:a", "aac", "-b:a", f"{SIZE_AUDIO_KBPS}k"]
        else:
            audio_maps = ["-map", "[aout]", *media.audio_encode_args(ext, media.bitrate_for(info))]
        if sep_input:
            audio_maps.append("-shortest")
    return {"inputs": inputs, "graph_v": graph_v, "graph_a": graph_a, "video": video_maps, "audio": audio_maps}


def _graph(*parts: list[str]) -> list[str]:
    joined = [g for part in parts for g in part]
    return ["-filter_complex", ";".join(joined)] if joined else []


def _separated_input(ctx, src: Path, p: dict, accurate: bool, tmp: str) -> list[str]:
    from app.core import separate

    ctx.progress(0.01, "sep_reading")
    segments = None if p["whole"] else p["segments"]
    mix = separate.decode(src, segments)
    inst, vocals = separate.split(mix, accurate=accurate, on_progress=lambda f: ctx.progress(0.03 + 0.47 * f, "sep_working"),
                                  cancelled=ctx.cancelled)
    wave = inst if p["audio_mode"] == "inst" else vocals
    wave = wave * min(1.0, 0.98 / max(float(np.abs(wave).max(initial=0)), 1e-9))  # 찢어지지 않게
    raw = Path(tmp) / "voice.f32"
    np.ascontiguousarray(wave.T, dtype=np.float32).tofile(raw)
    return ["-f", "f32le", "-ar", str(separate.RATE), "-ac", "2", "-i", str(raw)]


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    p = plan(info, options)
    has_v = info["has_video"]
    if has_v:
        ext = ".mp4" if p["size"] != "keep" else src.suffix.lower() if src.suffix.lower() in VIDEO_EXTS else ".mp4"
    else:
        ext = src.suffix.lower()
    out = ctx.new_output(src, ext=ext)

    with tempfile.TemporaryDirectory(prefix="mh-edit-") as tmp:
        span = (0.0, 1.0)
        sep_input = None
        if p["audio_mode"] in ("inst", "vocals"):
            sep_input = _separated_input(ctx, src, p, options.get("vocal_quality") == "accurate", tmp)
            span = (0.5, 1.0)
        a = build_args(src, info, p, ext, sep_input)
        ins, dur = a["inputs"], p["out_dur"]
        tail = [*media.container_args(ext), str(out)]
        both = [*_graph(a["graph_v"], a["graph_a"]), *a["video"]]

        if not (has_v and p["video_changed"]):
            media.run_ffmpeg(ctx, [*ins, *both, *a["audio"], *tail], dur, span)
            return
        if p["size"] == "keep":
            media.run_ffmpeg(ctx, [*ins, *both, *media.video_encode_args(ext), *a["audio"], *tail], dur, span)
            return

        # 목표 용량: 2-pass(1번째는 화면만 살펴보고, 2번째에 실제로 만든다)
        kbps = p["video_kbps"]
        x264 = ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{int(kbps)}k", "-maxrate", f"{int(kbps * 1.5)}k",
                "-bufsize", f"{int(kbps * 2)}k", "-pix_fmt", "yuv420p"]
        log = str(Path(files.short_path(tmp)) / "pass")  # x264 통계 파일은 한글 경로를 못 연다
        lo, hi = span
        mid = lo + (hi - lo) / 2
        media.run_ffmpeg(ctx, [*ins, *_graph(a["graph_v"]), *a["video"], *x264, "-pass", "1", "-passlogfile", log,
                               "-an", "-f", "null", "NUL"], dur, (lo, mid), "compress_pass1")
        media.run_ffmpeg(ctx, [*ins, *both, *x264, "-pass", "2", "-passlogfile", log, *a["audio"], *tail],
                         dur, (mid, hi), "compress_pass2")
