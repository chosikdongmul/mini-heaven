"""자연스러운 한국어 기본 목소리: Supertonic 3 (Supertone, 모델 BigScience OpenRAIL-M, 내 PC 안에서 onnxruntime).

추론 순서는 공식 파이썬 패키지 supertonic 1.3.1(MIT)의 core.py 를 옮긴 것:
글 → 글자 번호(unicode_indexer) → 길이 예측 → 글 인코더 → 흐름 정합(8번 다듬기) → 보코더(44.1kHz).
목소리는 여자 F1~F5, 남자 M1~M5(voice_styles/*.json 의 스타일 벡터).
모델 파일(약 400MB)은 처음 쓸 때 받는다(engines 의 model_supertonic).
"""

from __future__ import annotations

import json
import os
import re
import threading
from unicodedata import normalize

import numpy as np

from . import engines

VOICES = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"]
STEPS = 8
SPEED = 1.05  # 공식 기본값(1.0 보다 조금 빠르게 읽는 게 자연스럽다고 함)
MIN_SPEED, MAX_SPEED = 0.7, 2.0
CHUNK_KO = 120  # 한국어는 짧게 나눠 읽어야 안정적(공식 기본값)
SILENCE = 0.3

_EMOJI = re.compile("[\U0001f600-\U0001f64f\U0001f300-\U0001f5ff\U0001f680-\U0001f6ff\U0001f700-\U0001faff"
                    "☀-⛿✀-➿\U0001f1e6-\U0001f1ff]+")
_SYMBOLS = {"–": "-", "‑": "-", "—": "-", "¯": " ", "_": " ", "“": '"', "”": '"',
            "‘": "'", "’": "'", "´": "'", "`": "'", "[": " ", "]": " ", "|": " ", "/": " ", "#": " ",
            "→": " ", "←": " "}
_SPECIAL = re.compile(r"[♥☆♡©\\]")
_SPACING = [(re.compile(r" ([,.!?;:'])"), r"\1")]
_DUP_QUOTES = re.compile(r'(["\'`])\1+')
_ENDING = re.compile(r"[.!?;:,'\"')\]}…。」』】〉》›»]$")

_engine = None
_lock = threading.Lock()


def _folder():
    return engines.require("model_supertonic").parent.parent  # .../supertonic/onnx/vocoder.onnx → .../supertonic


def preprocess(text: str, lang: str = "ko") -> str:
    text = normalize("NFKD", text)
    text = _EMOJI.sub("", text)
    for a, b in _SYMBOLS.items():
        text = text.replace(a, b)
    text = _SPECIAL.sub("", text)
    text = text.replace("@", " at ")
    for pat, rep in _SPACING:
        text = pat.sub(rep, text)
    text = _DUP_QUOTES.sub(r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not _ENDING.search(text):
        text += "."
    return f"<{lang}>{text}</{lang}>"


class _Engine:
    def __init__(self) -> None:
        import onnxruntime as ort

        root = _folder()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)

        def sess(name):
            return ort.InferenceSession(str(root / "onnx" / f"{name}.onnx"), opts, providers=["CPUExecutionProvider"])

        self.dp, self.enc, self.est, self.voc = sess("duration_predictor"), sess("text_encoder"), sess("vector_estimator"), sess("vocoder")
        cfg = json.loads((root / "onnx" / "tts.json").read_text(encoding="utf-8"))
        self.sr = cfg["ae"]["sample_rate"]
        self.base_chunk = cfg["ae"]["base_chunk_size"]
        self.compress = cfg["ttl"]["chunk_compress_factor"]
        self.ldim = cfg["ttl"]["latent_dim"]
        self.indexer = json.loads((root / "onnx" / "unicode_indexer.json").read_text(encoding="utf-8"))
        self.styles: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self.root = root

    def style(self, name: str) -> tuple[np.ndarray, np.ndarray]:
        if name not in VOICES:
            name = VOICES[0]
        if name not in self.styles:
            d = json.loads((self.root / "voice_styles" / f"{name}.json").read_text(encoding="utf-8"))
            ttl = np.array(d["style_ttl"]["data"], np.float32).reshape(d["style_ttl"]["dims"])
            dp = np.array(d["style_dp"]["data"], np.float32).reshape(d["style_dp"]["dims"])
            self.styles[name] = (ttl, dp)
        return self.styles[name]

    def ids(self, text: str) -> tuple[np.ndarray, np.ndarray]:
        codes = [self.indexer[ord(c)] if ord(c) < len(self.indexer) else -1 for c in text]
        codes = [c for c in codes if c >= 0]  # 모델이 모르는 글자는 뺀다
        n = len(codes)
        return np.array([codes], np.int64), np.ones((1, 1, n), np.float32)

    def speak(self, text: str, voice: str, speed: float, seed: int) -> np.ndarray:
        ttl, dp = self.style(voice)
        text_ids, text_mask = self.ids(preprocess(text))
        dur = self.dp.run(None, {"text_ids": text_ids, "style_dp": dp, "text_mask": text_mask})[0] / speed
        emb = self.enc.run(None, {"text_ids": text_ids, "style_ttl": ttl, "text_mask": text_mask})[0]
        wav_len = (dur * self.sr).astype(np.int64)
        chunk = self.base_chunk * self.compress
        latent_len = int((dur.max() * self.sr + chunk - 1) // chunk)
        rng = np.random.default_rng(seed)
        xt = rng.standard_normal((1, self.ldim * self.compress, latent_len)).astype(np.float32)
        latent_lengths = (wav_len + chunk - 1) // chunk
        latent_mask = (np.arange(latent_len)[None, :] < latent_lengths[:, None]).astype(np.float32).reshape(1, 1, -1)
        xt *= latent_mask
        total = np.array([STEPS], np.float32)
        for step in range(STEPS):
            xt = self.est.run(None, {"noisy_latent": xt, "text_emb": emb, "style_ttl": ttl, "text_mask": text_mask,
                                     "latent_mask": latent_mask, "current_step": np.array([step], np.float32),
                                     "total_step": total})[0]
        wav = self.voc.run(None, {"latent": xt})[0].reshape(-1)
        return wav[: int(wav_len[0])].astype(np.float32)


def engine() -> _Engine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = _Engine()
        return _engine


def speak(text: str, voice: str = "F1", speed: float = SPEED, seed: int = 0) -> tuple[np.ndarray, int]:
    """글 한 묶음(120자 안쪽 권장) → (소리 float32, 44100)"""
    e = engine()
    return e.speak(text, voice, float(np.clip(speed, MIN_SPEED, MAX_SPEED)), seed), e.sr
