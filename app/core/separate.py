"""보컬 분리(MR 만들기): MDX-Net 'Inst HQ 3' ONNX 모델을 onnxruntime 으로 돌린다(PyTorch 없이).

모델은 스펙트로그램(왼·오른쪽 × 실수·허수 = 4장, 주파수 3072칸 × 시간 256칸)을 받아 반주 스펙트로그램을 낸다.
목소리 = 원래 소리 − 반주 × compensate(UVR 와 같은 방식).
- 빠름: 한 번 돌림
- 고품질: 소리를 뒤집어 한 번 더 돌려 평균(잡음이 줄어듦, 시간은 두 배)
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

from . import engines
from .jobs import ToolError

RATE = 44100
N_FFT = 6144
HOP = 1024
DIM_F = 3072
DIM_T = 256
COMPENSATE = 1.022
TRIM = N_FFT // 2
CHUNK = HOP * (DIM_T - 1)  # 조각 하나의 길이(표본)
GEN = CHUNK - 2 * TRIM  # 조각에서 실제로 쓰는 가운데 길이

_session = None
_lock = threading.Lock()
_WINDOW = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)  # 주기형 Hann


def _model():
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
            _session = ort.InferenceSession(str(engines.require("model_mdx")), opts, providers=["CPUExecutionProvider"])
        return _session


# ---------- STFT (torch.stft center=True 와 같게) ----------

def stft(x: np.ndarray) -> np.ndarray:
    """x: (채널, 표본) → (채널, 주파수 N_FFT/2+1, 프레임) 복소수"""
    pad = N_FFT // 2
    xp = np.pad(x, ((0, 0), (pad, pad)), mode="reflect")
    frames = 1 + (xp.shape[1] - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    seg = xp[:, idx] * _WINDOW  # (채널, 프레임, N_FFT)
    return np.fft.rfft(seg, axis=-1).transpose(0, 2, 1)


def istft(spec: np.ndarray, length: int) -> np.ndarray:
    """(채널, 주파수, 프레임) 복소수 → (채널, length)"""
    frames = spec.shape[2]
    seg = np.fft.irfft(spec.transpose(0, 2, 1), n=N_FFT, axis=-1).astype(np.float32) * _WINDOW
    total = N_FFT + HOP * (frames - 1)
    out = np.zeros((spec.shape[0], total), np.float32)
    norm = np.zeros(total, np.float32)
    w2 = _WINDOW ** 2
    for f in range(frames):
        s = f * HOP
        out[:, s:s + N_FFT] += seg[:, f]
        norm[s:s + N_FFT] += w2
    out /= np.maximum(norm, 1e-8)
    pad = N_FFT // 2
    return out[:, pad:pad + length]


def _to_model(chunk: np.ndarray) -> np.ndarray:
    """(2, CHUNK) → (1, 4, DIM_F, DIM_T)"""
    spec = stft(chunk)[:, :DIM_F]  # (2, DIM_F, DIM_T)
    return np.concatenate([spec.real, spec.imag], axis=0)[None].astype(np.float32)[:, [0, 2, 1, 3]]


def _from_model(out: np.ndarray) -> np.ndarray:
    """(1, 4, DIM_F, DIM_T) → (2, CHUNK)"""
    o = out[0][[0, 2, 1, 3]]  # 왼실·왼허·오실·오허 순서를 되돌림
    real, imag = o[:2], o[2:]
    spec = np.zeros((2, N_FFT // 2 + 1, DIM_T), np.complex64)
    spec[:, :DIM_F] = real + 1j * imag
    return istft(spec, CHUNK)


def instrumental(mix: np.ndarray, accurate: bool = False, on_progress=None, cancelled=None) -> np.ndarray:
    """mix: (2, 표본) float32 44.1kHz → 반주 (2, 표본)"""
    session = _model()
    name = session.get_inputs()[0].name
    n = mix.shape[1]
    pad = GEN - n % GEN
    padded = np.concatenate([np.zeros((2, TRIM), np.float32), mix, np.zeros((2, pad + TRIM), np.float32)], axis=1)
    pieces = []
    starts = list(range(0, n + pad, GEN))
    for k, s in enumerate(starts):
        if cancelled and cancelled():
            raise engines.Cancelled()
        chunk = padded[:, s:s + CHUNK]
        spec = _to_model(chunk)
        pred = session.run(None, {name: spec})[0]
        if accurate:
            pred = 0.5 * pred - 0.5 * session.run(None, {name: -spec})[0]
        wave = _from_model(pred)
        pieces.append(wave[:, TRIM:TRIM + GEN])
        if on_progress:
            on_progress((k + 1) / len(starts))
    return np.concatenate(pieces, axis=1)[:, :n] * COMPENSATE


def split(mix: np.ndarray, accurate: bool = False, on_progress=None, cancelled=None) -> tuple[np.ndarray, np.ndarray]:
    """(반주, 목소리)"""
    inst = instrumental(mix, accurate, on_progress, cancelled)
    return inst, mix - inst


def decode(src: Path, segments: list[tuple[float, float]] | None = None) -> np.ndarray:
    """FFmpeg로 44.1kHz 스테레오 float32 (2, 표본). 영상이면 소리만.
    segments 를 주면 그 구간들만 읽어 이어 붙인다(긴 영상에서 일부만 쓸 때 메모리를 아낌)."""
    from . import media

    info = media.probe(src)
    if not info["has_audio"]:
        raise ToolError("no_audio", "", name=src.name)
    pieces = []
    for seek in ([[]] if not segments else [["-ss", f"{s:.3f}", "-t", f"{e - s:.3f}"] for s, e in segments]):
        out = engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", *seek, "-i", str(src), "-map", "0:a:0",
                                         "-ac", "2", "-ar", str(RATE), "-f", "f32le", "pipe:1"], timeout=3600)
        if out.returncode != 0 or not out.stdout:
            raise ToolError("not_media", (out.stderr or b"").decode("utf-8", "replace")[-300:], name=src.name)
        data = np.frombuffer(out.stdout[: len(out.stdout) // 8 * 8], dtype=np.float32)
        pieces.append(data.reshape(-1, 2).T)
    return np.concatenate(pieces, axis=1) if len(pieces) > 1 else pieces[0].copy()
