"""말한 사람 나누기(화자 구분) — 내 PC 안에서, onnxruntime·numpy 만으로(다른 라이브러리 없이).

모델(처음 쓸 때 받기, engines/models/diarize):
- 말하는 때 찾기: pyannote segmentation-3.0 (MIT, sherpa-onnx 의 ONNX 판). 10초 창에서 '창 안의 사람'(최대 3명)이
  말하는 프레임(약 17ms)을 찾는다. 출력은 7가지 조합(아무도/1명씩/2명씩)이다.
- 목소리 지문: 3D-Speaker ERes2Net base (Apache-2.0). 80칸 fbank(Kaldi 방식) → 512차원.
흐름(sherpa-onnx speaker-diarization-onnx.py 와 같은 방식):
 1) 10초 창을 1초씩(긴 소리는 더 넓게) 옮기며 창마다 누가 언제 말하는지
 2) 창마다 사람별로 말한 부분만 이어 붙여 목소리 지문
 3) 지문을 코사인 거리로 묶기(완전 연결 계층 군집: 거리 문턱, 또는 정한 사람 수까지)
 4) 창들의 결과를 프레임마다 모아, 그 프레임에 말한 사람 수만큼 많이 잡힌 사람을 켠다 → 사람마다 말한 구간
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

RATE = 16000
THRESHOLD = 0.5          # 지문 코사인 거리가 이보다 가까우면 같은 사람
MIN_ON, MIN_OFF = 0.3, 0.5
MIN_EMB_SEC = 1.0        # 이보다 짧게 말한 조각의 지문은 흔들려서 묶을 때 빼고, 나중에 가장 가까운 사람에 붙인다
MAX_CHUNKS = 1500        # 창 수 상한(긴 회의는 창을 더 넓게 옮김 → 묶기 계산이 너무 커지지 않게)


@dataclass
class Turn:
    start: float
    end: float
    speaker: int          # 0부터, 처음 말한 순서


# ---------- 모델 ----------

def _session(path: Path):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


class Models:
    def __init__(self, segmentation: Path, embedding: Path) -> None:
        self.seg = _session(segmentation)
        meta = self.seg.get_modelmeta().custom_metadata_map
        self.window = int(meta["window_size"])
        self.rf_shift = int(meta["receptive_field_shift"])
        self.rf_size = int(meta["receptive_field_size"])
        self.local = int(meta["num_speakers"])
        self.classes = int(meta["num_classes"])
        self.emb = _session(embedding)
        emeta = self.emb.get_modelmeta().custom_metadata_map
        self.emb_scale = 1.0 if emeta.get("normalize_samples", "1") == "1" else 32768.0
        self.emb_mean = emeta.get("feature_normalize_type", "global-mean") == "global-mean"


def _powerset(classes: int, local: int) -> np.ndarray:
    """7가지 조합 → 3명 각각 켜짐(아무도, 1명씩, 2명씩)"""
    m = np.zeros((classes, local))
    k = 1
    for j in range(local):
        m[k, j] = 1
        k += 1
    for j in range(local):
        for n in range(j + 1, local):
            m[k, j] = m[k, n] = 1
            k += 1
    return m


# ---------- fbank (Kaldi 방식: 25ms 창, 10ms 간격, povey 창, 0.97 강조, 80 멜 20~7600Hz) ----------

_MEL_CACHE: dict = {}


def _mel_banks(bins: int = 80, nfft: int = 512, low: float = 20.0, high: float = RATE / 2 - 400) -> np.ndarray:
    key = (bins, nfft)
    if key not in _MEL_CACHE:
        mel = lambda f: 1127.0 * np.log(1.0 + f / 700.0)  # noqa: E731
        lo, hi = mel(low), mel(high)
        delta = (hi - lo) / (bins + 1)
        freqs = np.arange(nfft // 2) * RATE / nfft
        m = mel(freqs)
        banks = np.zeros((bins, nfft // 2 + 1), np.float32)
        for b in range(bins):
            left, center, right = lo + b * delta, lo + (b + 1) * delta, lo + (b + 2) * delta
            up = (m - left) / (center - left)
            down = (right - m) / (right - center)
            banks[b, : nfft // 2] = np.maximum(0.0, np.minimum(up, down))
        _MEL_CACHE[key] = banks
    return _MEL_CACHE[key]


def fbank(samples: np.ndarray) -> np.ndarray:
    """(표본) → (프레임, 80) log 멜 에너지. sherpa-onnx 목소리 지문과 같게: 멜 상한 7600Hz(=8000−400),
    가장자리를 자르지 않고(snip_edges=false) 프레임을 10ms 칸 가운데에 맞춤, 바깥은 거울처럼 되비춤."""
    size, shift, nfft = 400, 160, 512
    total = len(samples)
    n = (total + shift // 2) // shift
    if n == 0:
        return np.zeros((0, 80), np.float32)
    idx = np.arange(size)[None, :] + (shift * np.arange(n) + shift // 2 - size // 2)[:, None]
    idx = np.where(idx < 0, -idx - 1, idx)
    idx = np.where(idx >= total, 2 * total - 1 - idx, idx)
    frames = samples[np.clip(idx, 0, total - 1)].astype(np.float64)
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] *= 1 - 0.97
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(size) / (size - 1))) ** 0.85
    spec = np.abs(np.fft.rfft(frames * window, nfft)) ** 2
    energy = spec.astype(np.float32) @ _mel_banks().T
    return np.log(np.maximum(energy, np.finfo(np.float32).eps)).astype(np.float32)


def embedding(models: Models, samples: np.ndarray) -> np.ndarray:
    feats = fbank(samples * models.emb_scale)
    if models.emb_mean:
        feats = feats - feats.mean(axis=0, keepdims=True)
    out = models.emb.run(None, {models.emb.get_inputs()[0].name: feats[None]})[0][0]
    return out / max(float(np.linalg.norm(out)), 1e-9)


# ---------- 묶기 ----------

def cluster(emb: np.ndarray, n_speakers: int | None = None, threshold: float = THRESHOLD) -> np.ndarray:
    """완전 연결 계층 군집(코사인 거리). n_speakers 를 주면 그 수까지, 아니면 거리 문턱까지 합친다."""
    n = len(emb)
    if n <= 1:
        return np.zeros(n, int)
    d = (1.0 - emb @ emb.T).astype(np.float32)
    np.fill_diagonal(d, np.inf)
    label = np.arange(n)
    alive = np.ones(n, bool)
    clusters = n
    target = max(1, n_speakers) if n_speakers else 1
    while clusters > target:
        k = int(np.argmin(d))
        i, j = divmod(k, n)
        if not n_speakers and d[i, j] > threshold:
            break
        # j 를 i 에 합침: 완전 연결 = 두 묶음 중 먼 쪽 거리
        d[i, :] = np.maximum(d[i, :], d[j, :])
        d[:, i] = d[i, :]
        d[i, i] = np.inf
        d[j, :] = np.inf
        d[:, j] = np.inf
        alive[j] = False
        label[label == j] = i
        clusters -= 1
    _, out = np.unique(label, return_inverse=True)
    return out


# ---------- 전체 ----------

def diarize(models: Models, audio: np.ndarray, n_speakers: int | None = None,
            on_progress: Callable[[float], None] | None = None, cancelled: Callable[[], bool] | None = None) -> list[Turn]:
    """16kHz 모노 float32 → 사람마다 말한 구간(처음 말한 순서대로 0, 1, 2 …)"""
    win = models.window
    span_chunks = max(1, (len(audio) - win)) / RATE
    shift = RATE * max(1, math.ceil(span_chunks / MAX_CHUNKS))          # 보통 1초, 긴 회의는 더 넓게
    # 1) 창마다 말하는 때
    if len(audio) < win:
        starts = [0]
    else:
        starts = list(range(0, len(audio) - win + 1, shift))
        if (len(audio) - win) % shift:
            starts.append(starts[-1] + shift)
    chunks = np.zeros((len(starts), win), np.float32)
    for c, s in enumerate(starts):
        piece = audio[s:s + win]
        chunks[c, :len(piece)] = piece
    outs = []
    name = models.seg.get_inputs()[0].name
    for b in range(0, len(chunks), 32):
        if cancelled and cancelled():
            raise InterruptedError()
        outs.append(models.seg.run(None, {name: chunks[b:b + 32, None, :]})[0])
        if on_progress:
            on_progress(0.3 * min(1.0, (b + 32) / len(chunks)))
    y = np.concatenate(outs)                                           # (창, 프레임, 7)
    labels = _powerset(models.classes, models.local)[np.argmax(y, -1)]  # (창, 프레임, 3)
    frames_per = labels.shape[1]

    # 프레임마다 말한 사람 수(창들의 평균)
    total = int((win + (len(starts) - 1) * shift) / models.rf_shift) + 1
    count = np.zeros(total)
    seen = np.zeros(total)
    for c, s in enumerate(starts):
        f0 = int(s / models.rf_shift + 0.5)
        count[f0:f0 + frames_per] += labels[c].sum(-1)[: total - f0]
        seen[f0:f0 + frames_per] += 1
    speakers_per_frame = (count / np.maximum(seen, 1e-12) + 0.5).astype(int)
    if speakers_per_frame.max(initial=0) == 0:
        return []

    # 2) 창마다 사람별 목소리 지문
    pairs, embs, secs = [], [], []
    jobs = [(c, j) for c in range(len(starts)) for j in range(models.local) if labels[c, :, j].sum() >= 10]
    for k, (c, j) in enumerate(jobs):
        if cancelled and cancelled():
            raise InterruptedError()
        on = labels[c, :, j] > 0
        parts, f = [], 0
        while f < frames_per:
            if on[f]:
                g = f
                while g < frames_per and on[g]:
                    g += 1
                a = starts[c] + int(f / frames_per * win)
                b = starts[c] + int(g / frames_per * win)
                parts.append(audio[a:b])
                f = g
            else:
                f += 1
        samples = np.concatenate(parts) if parts else np.zeros(0, np.float32)
        if len(samples) < 400:
            continue
        pairs.append((c, j))
        embs.append(embedding(models, samples))
        secs.append(len(samples) / RATE)
        if on_progress and k % 8 == 0:
            on_progress(0.3 + 0.6 * k / max(1, len(jobs)))
    if not embs:
        return []

    # 3) 묶기: 충분히 길게 말한 조각으로 사람을 정하고, 짧은 조각은 가장 가까운 사람(지문 평균)에 붙인다
    E = np.stack(embs)
    sure = np.array(secs) >= MIN_EMB_SEC
    if sure.sum() < 2:
        sure[:] = True
    cl = np.zeros(len(E), int)
    cl[sure] = cluster(E[sure], n_speakers)
    n_cl = int(cl[sure].max()) + 1
    centers = np.stack([E[sure][cl[sure] == k].mean(0) for k in range(n_cl)])
    centers /= np.maximum(np.linalg.norm(centers, axis=1, keepdims=True), 1e-9)
    if (~sure).any():
        cl[~sure] = np.argmax(E[~sure] @ centers.T, axis=1)
    to_cluster = {pair: int(k) for pair, k in zip(pairs, cl)}

    # 4) 프레임마다 모으기
    votes = np.zeros((total, n_cl))
    for c, s in enumerate(starts):
        f0 = int(s / models.rf_shift + 0.5)
        for j in range(models.local):
            k = to_cluster.get((c, j))
            if k is not None:
                votes[f0:f0 + frames_per, k] += labels[c, :, j][: total - f0]
    stop = int(len(audio) / models.rf_shift)
    votes, speakers_per_frame = votes[:stop], speakers_per_frame[:stop]
    final = np.zeros_like(votes)
    order = np.argsort(-votes, axis=-1)
    for f in range(len(votes)):
        for r in range(min(speakers_per_frame[f], n_cl)):
            final[f, order[f, r]] = 1

    scale = models.rf_shift / RATE
    offset = models.rf_size / RATE * 0.5
    turns: list[Turn] = []
    for k in range(n_cl):
        on = final[:, k] > 0.5
        segs: list[list[float]] = []
        f = 0
        while f < len(on):
            if on[f]:
                g = f
                while g < len(on) and on[g]:
                    g += 1
                a, b = f * scale + offset, g * scale + offset
                if segs and a - segs[-1][1] <= MIN_OFF:
                    segs[-1][1] = b
                else:
                    segs.append([a, b])
                f = g
            else:
                f += 1
        turns += [Turn(a, b, k) for a, b in segs if b - a >= MIN_ON]
    turns.sort(key=lambda t: t.start)
    # 처음 말한 순서로 번호를 다시 매김
    first: dict[int, int] = {}
    for t in turns:
        first.setdefault(t.speaker, len(first))
    for t in turns:
        t.speaker = first[t.speaker]
    if on_progress:
        on_progress(1.0)
    return turns
