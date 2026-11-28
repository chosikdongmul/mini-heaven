"""화면 녹화(가볍게): 그래픽카드가 화면을 바로 넘겨주는 방식(ddagrab, 창은 gfxcapture)으로 찍고,
가능하면 그래픽카드 인코더로 저장해 CPU를 거의 쓰지 않는다.

인코더 고르기(처음 한 번 시험해 보고 기억): NVIDIA NVENC → Intel Quick Sync → AMD AMF → 윈도우 기본 하드웨어(MF) → CPU(x264 가장 빠른 설정)
- 이 PC(인텔 Arc)에서 1080p30 녹화: Quick Sync 약 1%, x264 ultrafast 약 5%(움직임 많으면 더), gdigrab 옛 방식 약 5%.
녹화 중에는 MKV로 쓰고(앱이 갑자기 꺼져도 앞부분은 남음), 끝나면 MP4(그대로 옮겨 담기)나 GIF로 바꾼다.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import engines

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# (id, 이름, 영상 뒤에 붙일 필터, 인코더 인자). {bitrate} 는 화면 크기에 맞춰 채운다.
ENCODERS = [
    ("nvenc", "NVIDIA", "", ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "25"]),
    ("qsv", "Intel Quick Sync", ",hwmap=derive_device=qsv,format=qsv",
     ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "25"]),
    ("amf", "AMD", "", ["-c:v", "h264_amf", "-usage", "lowlatency", "-quality", "speed", "-rc", "cqp", "-qp_i", "24", "-qp_p", "26"]),
    ("mf", "Windows", ",hwdownload,format=bgra,format=nv12", ["-c:v", "h264_mf", "-hw_encoding", "1", "-b:v", "{bitrate}"]),
    ("x264", "CPU", ",hwdownload,format=bgra,format=yuv420p", ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23"]),
]

_chosen: tuple | None = None
_lock = threading.Lock()


def _ffmpeg() -> str:
    return str(engines.require("ffmpeg"))


def _probe(enc: tuple) -> bool:
    """이 인코더로 화면 몇 장을 실제로 찍어 본다(파일은 안 만듦)."""
    _id, _name, chain, args = enc
    args = [a.replace("{bitrate}", "4M") for a in args]
    cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-filter_complex",
           f"ddagrab=output_idx=0:framerate=10{chain}", *args, "-frames:v", "5", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=15, creationflags=_NO_WINDOW)
        return r.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def encoder() -> tuple:
    """이 PC에서 쓸 인코더(처음 한 번 시험해서 고르고, 앱이 켜져 있는 동안 기억)."""
    global _chosen
    with _lock:
        if _chosen is None:
            _chosen = next((e for e in ENCODERS if _probe(e)), ENCODERS[-1])
        return _chosen


def encoder_info() -> dict:
    e = encoder()
    return {"id": e[0], "name": e[1], "gpu": e[0] != "x264"}


# ---------- 마이크 ----------

def audio_devices() -> list[dict]:
    """DirectShow 소리 입력 장치: [{"id": 바꿔 쓸 이름, "name": 보이는 이름}]"""
    try:
        r = subprocess.run([_ffmpeg(), "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                           capture_output=True, timeout=15, creationflags=_NO_WINDOW)
    except (subprocess.TimeoutExpired, OSError):
        return []
    text = r.stderr.decode("utf-8", "replace")
    out: list[dict] = []
    last: dict | None = None
    for line in text.splitlines():
        m = re.search(r'"(.+)" \(audio\)', line)
        if m:
            last = {"id": m.group(1), "name": m.group(1)}
            out.append(last)
            continue
        m = re.search(r'Alternative name "(.+)"', line)
        if m and last is not None and last["id"] == last["name"]:
            last["id"] = m.group(1)  # 이름이 같은 장치가 둘이어도 정확히 고르게
    return out


# ---------- 녹화 ----------

@dataclass
class Target:
    kind: str  # full | region | window
    hwnd: int = 0
    box: tuple[int, int, int, int] | None = None  # (x, y, w, h) 화면 전체 기준 실제 픽셀(주 모니터 왼쪽 위가 0,0)
    monitor: dict | None = None  # 주 모니터가 아닌 곳의 영역이면 그 모니터 {left, top, width, height, hmonitor}


def primary_size() -> tuple[int, int]:
    """주 화면의 실제 픽셀 크기(화면 배율 150% 같은 설정과 상관없이). ddagrab 이 찍는 크기와 같다."""
    import mss

    with (mss.MSS() if hasattr(mss, "MSS") else mss.mss()) as sct:
        m = sct.monitors[1]
        return int(m["width"]), int(m["height"])


def _even(v: int) -> int:
    return max(2, int(v) // 2 * 2)


def source_filter(target: Target, fps: int) -> str:
    if target.kind == "window" and target.hwnd:
        # 창만: 다른 창에 가려지거나 움직여도 그 창만 찍힌다. 크기는 짝수로(인코더 조건)
        return f"gfxcapture=hwnd={int(target.hwnd)}:max_framerate={fps}:width=-2:height=-2:capture_cursor=1"
    if target.kind == "region" and target.box and target.monitor:
        # 다른 모니터의 영역: 그 모니터를 통째로 받으며 바깥을 잘라 낸다(그래픽카드로, ddagrab 처럼 가볍게)
        m = target.monitor
        x, y, w, h = target.box
        cl, ct = max(0, int(x - m["left"])), max(0, int(y - m["top"]))
        w, h = min(_even(w), m["width"] - cl), min(_even(h), m["height"] - ct)
        cr, cb = max(0, m["width"] - cl - w), max(0, m["height"] - ct - h)
        return (f"gfxcapture=hmonitor={int(m['hmonitor'])}:max_framerate={fps}:capture_cursor=1:"
                f"crop_left={cl}:crop_top={ct}:crop_right={cr}:crop_bottom={cb}:width=-2:height=-2")
    src = f"ddagrab=output_idx=0:framerate={fps}:draw_mouse=1"
    if target.kind == "region" and target.box:
        x, y, w, h = target.box
        src += f":offset_x={int(x)}:offset_y={int(y)}:video_size={_even(w)}x{_even(h)}"
    return src


class Recording:
    """FFmpeg 하나로 녹화한다. stop()은 'q'를 보내 파일을 제대로 마무리하게 한다."""

    def __init__(self, target: Target, out_mkv: Path, fps: int = 30, mic: str = "", size_hint: tuple[int, int] = (1920, 1080)):
        enc_id, _name, chain, enc_args = encoder()
        pixels = size_hint[0] * size_hint[1]
        bitrate = f"{max(2, min(16, round(pixels / 1e6 * 4 * fps / 30)))}M"
        enc_args = [a.replace("{bitrate}", bitrate) for a in enc_args]
        cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
        if mic:
            cmd += ["-f", "dshow", "-thread_queue_size", "1024", "-audio_buffer_size", "50", "-i", f"audio={mic}"]
        graph = f"{source_filter(target, fps)}{chain}[v]"
        cmd += ["-filter_complex", graph, "-map", "[v]"]
        if mic:
            cmd += ["-map", "0:a", "-c:a", "aac", "-b:a", "160k"]
        cmd += [*enc_args, "-g", str(fps * 2), "-progress", "pipe:1", "-nostats", str(out_mkv)]
        self.cmd = cmd
        self.out = out_mkv
        self.encoder = enc_id
        self.started = time.time()
        self.frames = 0  # FFmpeg가 알려 주는 찍은 장면 수(-progress)
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=_NO_WINDOW)
        self._err: list[bytes] = []
        self._readers = [threading.Thread(target=self._read_err, daemon=True),
                         threading.Thread(target=self._read_progress, daemon=True)]
        for r in self._readers:
            r.start()

    def _read_err(self) -> None:
        assert self.proc.stderr
        for line in self.proc.stderr:
            self._err.append(line)
            del self._err[:-30]

    def _read_progress(self) -> None:
        assert self.proc.stdout
        for line in self.proc.stdout:
            if line.startswith(b"frame="):
                try:
                    self.frames = int(line[6:].strip() or 0)
                except ValueError:
                    pass

    @property
    def error_text(self) -> str:
        return b"".join(self._err).decode("utf-8", "replace")[-600:]

    def alive(self) -> bool:
        return self.proc.poll() is None

    def elapsed(self) -> float:
        return time.time() - self.started

    def stop(self, timeout: float = 20) -> int:
        if self.alive():
            try:
                assert self.proc.stdin
                self.proc.stdin.write(b"q")
                self.proc.stdin.flush()
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        for r in self._readers:  # 마지막 오류 글까지 다 읽고
            r.join(2)
        return self.proc.returncode if self.proc.returncode is not None else -1


def gif_filter(width: int = 800, fps: int = 12) -> str:
    """GIF: 너비를 width 이하로(0이면 원래 크기), 초당 fps 장, 장면마다 맞춘 256색 팔레트"""
    scale = f"scale='min({width},iw)':-2:flags=lanczos," if width else ""
    return (f"[0:v]fps={fps},{scale}split[a][b];"
            "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4")


# ---------- 녹화 한 번(도구와 화면이 함께 씀) ----------

STOP = threading.Event()  # 막대·단축키·앱의 '끝내기' 버튼이 모두 이것을 켠다
PAUSED = threading.Event()  # 막대의 '일시정지'(켜져 있는 동안은 찍지 않는다)
START = threading.Event()  # 준비 상태에서 '녹화 시작'(막대 단추·Ctrl+Alt+R·앱 단추)
_start_opts = {"countdown": True}
# 앱(api.py)이 채운다: begin() 녹화 시작 직전(내 창 내리기·막대·단축키), end() 끝난 뒤(되돌리기)
hooks: dict = {"begin": None, "end": None, "bar": None}  # bar(state, n): 막대 모양 바꾸기(ready·count·recording)
_active = threading.Event()
live = threading.Event()  # FFmpeg가 실제로 파일을 쓰기 시작했음


def is_recording() -> bool:
    return _active.is_set()


def request_stop() -> bool:
    if not _active.is_set():
        return False
    STOP.set()
    return True


def request_start(countdown: bool = True) -> bool:
    """준비 상태에서 녹화를 시작한다. countdown 이면 3·2·1 뒤에"""
    if not _active.is_set() or START.is_set():
        return False
    _start_opts["countdown"] = countdown
    START.set()
    return True


def hotkey_action() -> None:
    """Ctrl+Alt+R: 준비 중이면 바로 시작, 녹화 중이면 끝내기"""
    if _active.is_set() and not START.is_set():
        request_start(countdown=False)
    else:
        request_stop()


def bar(state: str, n: int = 0) -> None:
    if hooks.get("bar"):
        try:
            hooks["bar"](state, n)
        except Exception:
            pass


def wait_start(progress) -> bool:
    """'녹화 시작'을 기다린다(그동안 progress('rec_ready')). 시작이면 True, 준비 중에 끝내기(취소)면 False.
    progress 는 작업이 취소되면 예외를 낸다."""
    shown = 0.0
    while not START.wait(0.1):
        if STOP.is_set():
            return False
        if time.time() - shown > 0.5:
            shown = time.time()
            progress("rec_ready")
    if _start_opts["countdown"]:
        for n in (3, 2, 1):
            bar("count", n)
            progress("rec_countdown", n=n)
            if STOP.wait(1.0):
                return False
    return not STOP.is_set()


def toggle_pause() -> bool:
    """일시정지 ↔ 다시 시작. 바뀐 뒤 일시정지 중이면 True"""
    if not _active.is_set():
        return False
    if PAUSED.is_set():
        PAUSED.clear()
    else:
        PAUSED.set()
    return PAUSED.is_set()


# 녹화가 끝나면 바로 저장하지 않고 화면에서 확인받는다(저장·다시 녹화·버리기, 앞뒤 자르기)
_review_lock = threading.Lock()
_review: dict = {"job": None, "event": threading.Event(), "decision": None}


def review_wait(job_id: str, cancelled, timeout: float = 6 * 3600) -> dict:
    """화면의 결정({action: save|again|discard, start, end})을 기다린다. 취소되면 discard"""
    with _review_lock:
        _review.update(job=job_id, decision=None)
        _review["event"].clear()
    waited = 0.0
    while not _review["event"].wait(0.2):
        waited += 0.2
        if (cancelled and cancelled()) or waited > timeout:
            return {"action": "discard"}
    with _review_lock:
        decision = _review["decision"] or {"action": "discard"}
        _review.update(job=None, decision=None)
    return decision


def review_decide(job_id: str, action: str, start: float = 0.0, end: float | None = None) -> bool:
    if action not in ("save", "again", "discard"):
        return False
    with _review_lock:
        if _review["job"] != job_id:
            return False
        _review["decision"] = {"action": action, "start": max(0.0, float(start or 0)), "end": None if end is None else float(end)}
        _review["event"].set()
    return True


def join_parts(parts: list[Path], out: Path) -> None:
    """일시정지로 나뉜 조각(MKV)을 다시 압축하지 않고 하나로 잇는다."""
    if len(parts) == 1:
        parts[0].replace(out)
        return
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    try:
        subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-map", "0", "-c", "copy", str(out)], capture_output=True, creationflags=_NO_WINDOW, timeout=600)
    finally:
        listing.unlink(missing_ok=True)
        for p in parts:
            p.unlink(missing_ok=True)


def begin_session(kind: str, box: tuple[int, int, int, int] | None = None, ready: bool = True) -> None:
    """ready: 바로 찍지 않고 '녹화 시작'을 기다린다(막대에 [녹화 시작] [취소])"""
    STOP.clear()
    PAUSED.clear()
    if ready:
        START.clear()
    else:
        START.set()
    live.clear()
    _active.set()
    if hooks["begin"]:
        try:
            hooks["begin"](kind, box)
        except Exception:
            pass


def end_session() -> None:
    _active.clear()
    PAUSED.clear()
    START.clear()
    live.clear()
    if hooks["end"]:
        try:
            hooks["end"]()
        except Exception:
            pass
