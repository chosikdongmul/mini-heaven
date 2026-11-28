"""화면 녹화: 막대의 '끝내기'·Ctrl+Alt+R·앱의 버튼으로 끝낸다. 취소하면 녹화한 것을 버린다.
막대의 '일시정지'를 누르면 그동안은 찍지 않고(조각을 나눠 찍은 뒤 다시 압축 없이 이어 붙임).

녹화는 MKV로 하고(앱이 갑자기 꺼져도 앞부분이 남음), 끝나면 MP4로 옮겨 담거나(다시 인코딩 안 함) GIF로 바꾼다.
결과는 '동영상\미니프로그램천국'(설정에서 정한 폴더가 있으면 거기).
"""

from __future__ import annotations

import ctypes
import datetime as dt
import time

from app.core import engines, media, recorder
from app.core.jobs import ToolError


def _target(options) -> tuple[recorder.Target, tuple[int, int]]:
    kind = options.get("target", "full")
    if kind == "region":
        try:
            x, y, w, h = (int(float(v)) for v in str(options.get("region", "")).split(","))
        except ValueError:
            raise ToolError("record_no_region") from None
        if w < 16 or h < 16:
            raise ToolError("record_no_region")
        return recorder.Target("region", box=(x, y, w, h), monitor=_other_monitor(x, y, w, h)), (w, h)
    if kind == "window":
        hwnd = int(options.get("hwnd") or 0)
        if not hwnd or not ctypes.windll.user32.IsWindow(hwnd):
            raise ToolError("record_no_window")
        from app.core import capture

        rect = capture.window_rect(hwnd) or (0, 0, 1920, 1080)
        return recorder.Target("window", hwnd=hwnd), (rect[2], rect[3])
    return recorder.Target("full"), recorder.primary_size()


def _other_monitor(x: int, y: int, w: int, h: int) -> dict | None:
    """영역 가운데가 주 모니터가 아닌 모니터에 있으면 그 모니터(+ HMONITOR). 주 모니터면 None"""
    from app.core import capture

    cx, cy = x + w / 2, y + h / 2
    for m in capture.monitors():
        if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
            if m["primary"]:
                return None
            s = capture._logical_scale()

            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.restype = ctypes.c_void_p
            hmon = user32.MonitorFromPoint(POINT(round(cx * s), round(cy * s)), 2)  # MONITOR_DEFAULTTONEAREST
            return {**m, "hmonitor": int(hmon or 0)} if hmon else None
    return None


def _window_box(hwnd: int) -> tuple[int, int, int, int]:
    """창 자리(주 화면 안으로 자름)"""
    from app.core import capture

    x, y, w, h = capture.window_rect(hwnd) or (0, 0, 640, 360)
    sw, sh = recorder.primary_size()  # 실제 픽셀(창 자리도 실제 픽셀)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(sw, x + w), min(sh, y + h)
    if x1 - x0 < 16 or y1 - y0 < 16:
        return 0, 0, sw, sh
    return x0, y0, x1 - x0, y1 - y0


def _clock(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def run(ctx, inputs, options):
    target, size = _target(options)
    fmt = options.get("format", "mp4")
    fps = int(options.get("fps") or 30)
    folder = ctx.new_output_dir(kind="videos")
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    mkv = folder / f"화면 녹화 {stamp}.mkv"
    parts: list = []  # 일시정지로 나뉜 조각들
    recorder.encoder()  # 처음이면 인코더를 시험해 고른다(창을 내리기 전에)
    ready = bool(options.get("ready", True))
    recorder.begin_session(target.kind, target.box, ready=ready)
    rec = None
    recorded = 0.0  # 일시정지를 뺀 녹화 시간
    mic = str(options.get("mic") or "")

    def start():
        part = folder / f"화면 녹화 {stamp}.part{len(parts)}.mkv"
        parts.append(part)
        return recorder.Recording(target, part, fps=fps, mic=mic, size_hint=size)

    try:
        ctx.sleep(0.5)  # 내 창이 내려가는 동안
        # 준비: 고른 영역 테두리와 막대의 [녹화 시작]을 눌러야(또는 Ctrl+Alt+R) 찍기 시작
        if not recorder.wait_start(lambda code, **p: ctx.progress(0.0, code, **p)):
            raise engines.Cancelled()
        recorder.bar("recording")
        rec = start()
        for _ in range(100):  # 실제로 찍기 시작할 때까지(최대 10초). 창 녹화는 창이 바뀔 때만 장면이 온다
            if rec.frames > 0 or not rec.alive():
                break
            if target.kind == "window" and rec.elapsed() > 4:
                # 그 창이 장면을 보내 주지 않으면(그리지 않는 창 등) 화면에서 그 창 자리를 찍는다
                rec.stop()
                parts.pop().unlink(missing_ok=True)
                target = recorder.Target("region", box=_window_box(target.hwnd))
                rec = start()
            ctx.sleep(0.1)
        recorder.live.set()
        shown = 0.0
        while not recorder.STOP.wait(0.1):  # 일시정지·끝내기에 빨리 반응하게 자주 본다(진행 표시는 0.5초마다)
            if recorder.PAUSED.is_set():
                if rec is not None:  # 일시정지: 지금 조각을 마무리
                    recorded += rec.elapsed()
                    rec.stop()
                    rec = None
                if time.time() - shown > 0.5:
                    shown = time.time()
                    ctx.progress(0.0, "rec_paused", time=_clock(recorded))
                continue
            if rec is None:  # 다시 시작: 새 조각
                rec = start()
            if not rec.alive():
                break
            if time.time() - shown > 0.5:
                shown = time.time()
                ctx.progress(0.0, "rec_recording", time=_clock(recorded + rec.elapsed()))
    finally:
        code = rec.stop() if rec else 0
        recorder.end_session()
    parts = [p for p in parts if p.is_file() and p.stat().st_size > 0]
    if not parts:
        raise ToolError("record_failed", rec.error_text if rec else "", exit=code)
    recorder.join_parts(parts, mkv)
    if not mkv.is_file() or mkv.stat().st_size == 0:
        raise ToolError("record_failed", "", exit=code)
    info = media.probe(mkv)
    start, end = 0.0, info["duration"]
    if options.get("review", True):
        decision = _review(ctx, mkv, info)
        if decision["action"] != "save":
            mkv.unlink(missing_ok=True)
            ctx.note("rec_again" if decision["action"] == "again" else "rec_discarded")
            return
        start = min(max(0.0, decision.get("start") or 0.0), info["duration"])
        end = min(decision.get("end") or info["duration"], info["duration"])
        if end - start < 0.2:
            start, end = 0.0, info["duration"]
    trimmed = start > 0.05 or end < info["duration"] - 0.05
    cut = ["-ss", f"{start:.3f}", "-to", f"{end:.3f}"] if trimmed else []
    length = end - start
    if fmt == "gif":
        out = folder / f"화면 녹화 {stamp}.gif"
        width = int(options.get("gif_width") or 0) if str(options.get("gif_width", "800")).isdigit() else 0
        gif_fps = int(options.get("gif_fps") or 15)
        media.run_ffmpeg(ctx, [*cut, "-i", str(mkv), "-filter_complex", recorder.gif_filter(width, gif_fps), "-loop", "0", str(out)],
                         length, message="rec_converting")
    else:
        out = folder / f"화면 녹화 {stamp}.mp4"
        if trimmed:  # 자른 곳이 정확하도록 다시 압축(자르지 않으면 그대로 옮겨 담기만)
            media.run_ffmpeg(ctx, [*cut, "-i", str(mkv), "-map", "0", *media.video_encode_args(".mp4"), "-c:a", "aac", "-b:a", "160k",
                                   "-movflags", "+faststart", str(out)], length, message="rec_converting")
        else:
            media.run_ffmpeg(ctx, ["-i", str(mkv), "-map", "0", "-c", "copy", "-movflags", "+faststart", str(out)],
                             length, message="rec_converting")
    mkv.unlink(missing_ok=True)
    ctx.note("rec_saved", time=_clock(length), encoder=recorder.encoder()[1])


def _review(ctx, mkv, info) -> dict:
    """확인용 MP4(다시 압축 없이 옮겨 담기)를 만들어 화면에 보여 주고 결정을 기다린다."""
    import uuid

    from app.core import paths

    folder = paths.data_dir() / "rec-review"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.mp4"):  # 지난번 것이 남아 있으면(아직 열려 있으면 다음에)
        _remove_quietly(old)
    preview = folder / f"review-{uuid.uuid4().hex[:8]}.mp4"
    try:
        media.run_ffmpeg(ctx, ["-i", str(mkv), "-map", "0", "-c", "copy", "-movflags", "+faststart", str(preview)],
                         info["duration"], message="rec_preparing")
        ctx.progress(0.0, "rec_review", path=str(preview), duration=round(info["duration"], 2),
                     width=info["width"] or 0, height=info["height"] or 0, size=mkv.stat().st_size)
        return recorder.review_wait(ctx.job_id, ctx.cancelled)
    finally:
        # 화면이 아직 확인용 영상을 읽는 중이면(긴 녹화를 재생하다 바로 [저장]) 윈도우가 지우기를 막는다.
        # 그 때문에 녹화 전체가 실패하던 문제: 못 지우면 두었다가 다음 녹화 때 지운다.
        _remove_quietly(preview)


def _remove_quietly(path) -> None:
    import time

    for _ in range(10):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(0.2)
