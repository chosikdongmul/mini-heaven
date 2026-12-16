"""마이크 녹음(받아쓰기의 '녹음하고 받아쓰기'): 회의를 노트북으로 바로 녹음한다.

FFmpeg(DirectShow)가 마이크 소리를 16kHz 모노로 넘겨주면(받아쓰기 AI가 쓰는 그대로) 여기서 WAV로 쓴다.
- 일시정지: 소리는 계속 받되 파일에 쓰지 않는다(다시 켤 때 장치를 새로 열지 않아 바로 이어짐).
- 소리 크기: 0.1초마다 계산해 화면의 막대로.
- 앱이 갑자기 꺼져도 그때까지 녹음한 것은 남게 WAV 머리(길이)를 몇 초마다 고쳐 쓴다.
- 녹음·받아쓰기 동안 컴퓨터가 잠자기로 들어가지 않게 한다(keep_awake, 덮개를 닫는 것은 막지 못함).
한 번에 하나만 녹음한다. 끝내기·일시정지는 화면(api.mic_stop·mic_pause)이 부른다.
"""

from __future__ import annotations

import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import engines

RATE = 16000
BYTES_PER_SEC = RATE * 2  # 16비트 모노
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

STOP = threading.Event()
PAUSED = threading.Event()
_active = threading.Event()


def is_recording() -> bool:
    return _active.is_set()


def request_stop() -> bool:
    if not _active.is_set():
        return False
    STOP.set()
    return True


def toggle_pause() -> bool:
    """일시정지를 켜고 끈다. 돌려주는 값은 바뀐 뒤 일시정지인지."""
    if not _active.is_set():
        return False
    if PAUSED.is_set():
        PAUSED.clear()
    else:
        PAUSED.set()
    return PAUSED.is_set()


def input_args(device: str) -> list[str]:
    """FFmpeg 입력(시험에서는 파일을 실제 속도로 읽는 것으로 바꾼다)."""
    return ["-f", "dshow", "-audio_buffer_size", "50", "-i", f"audio={device}"]


def _header(data_bytes: int) -> bytes:
    return (b"RIFF" + struct.pack("<I", 36 + data_bytes) + b"WAVE"
            + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, BYTES_PER_SEC, 2, 16)
            + b"data" + struct.pack("<I", data_bytes))


def level(chunk: bytes) -> float:
    """소리 크기 0~1(-60dB 이하는 0)."""
    import numpy as np

    samples = np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype="<i2").astype(np.float32)
    if not samples.size:
        return 0.0
    rms = float(np.sqrt(np.mean(samples * samples))) / 32768.0
    if rms <= 1e-6:
        return 0.0
    db = 20 * np.log10(rms)
    return round(max(0.0, min(1.0, (db + 60) / 60)), 3)


def keep_awake(on: bool) -> None:
    """이 스레드가 일하는 동안 잠자기로 들어가지 않게(같은 스레드에서 False 로 풀기)."""
    try:
        import ctypes

        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
    except (AttributeError, OSError):
        pass


class MicError(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def record(out_wav: Path, device: str, report: Callable[[str, float, float], None],
           cancelled: Callable[[], bool]) -> dict:
    """끝내기(또는 취소)까지 녹음한다. report(상태, 녹음한 초, 소리 크기)를 0.25초마다 부른다.

    돌려주는 값: {"seconds": 녹음한 길이, "stopped": 끝내기를 눌렀는지(아니면 장치가 끊김)}.
    취소돼도 파일은 그대로 남긴다(회의 녹음을 잃지 않게). 아무것도 못 받으면 MicError."""
    if _active.is_set():
        raise MicError("busy")
    STOP.clear()
    PAUSED.clear()
    _active.set()
    cmd = [str(engines.require("ffmpeg")), "-hide_banner", "-loglevel", "error", *input_args(device),
           "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=_NO_WINDOW)
    err: list[bytes] = []
    threading.Thread(target=lambda: err.extend(proc.stderr or []), daemon=True).start()
    written = 0
    stopped = False
    try:
        with open(out_wav, "wb") as f:
            f.write(_header(0))
            last_report = last_header = 0.0
            chunk_size = BYTES_PER_SEC // 10
            while True:
                chunk = proc.stdout.read(chunk_size) if proc.stdout else b""
                if not chunk:
                    break
                paused = PAUSED.is_set()
                if not paused:
                    f.write(chunk)
                    written += len(chunk)
                now = time.monotonic()
                if now - last_header > 3:  # 갑자기 꺼져도 열리는 파일이 되게
                    last_header = now
                    pos = f.tell()
                    f.seek(0)
                    f.write(_header(written))
                    f.seek(pos)
                    f.flush()
                if now - last_report > 0.25:
                    last_report = now
                    report("paused" if paused else "recording", written / BYTES_PER_SEC, 0.0 if paused else level(chunk))
                if STOP.is_set() or cancelled():
                    stopped = STOP.is_set()
                    break
            f.seek(0)
            f.write(_header(written))
    finally:
        if proc.stdin:
            try:
                if proc.poll() is None:
                    proc.stdin.write(b"q")
                    proc.stdin.flush()
            except OSError:
                pass
            try:
                proc.stdin.close()
            except OSError:  # FFmpeg 가 먼저 끝났으면(장치 없음 등) 닫을 때도 오류가 날 수 있다
                pass
        if proc.poll() is None:
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
        _active.clear()
        STOP.clear()
        PAUSED.clear()
    if written == 0:
        out_wav.unlink(missing_ok=True)
        raise MicError(b"".join(err).decode("utf-8", "replace")[-600:])
    return {"seconds": written / BYTES_PER_SEC, "stopped": stopped}
