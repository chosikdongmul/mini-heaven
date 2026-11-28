"""음성 읽기: 글을 문장 묶음으로 나눠 윈도우 목소리로 읽고(core/tts), 보이스 모델을 골랐으면 그 목소리로 바꾼다(core/voice)."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import numpy as np

from app.core import media, supertonic, textenc, tts, voice, voicemodels
from app.core.jobs import ToolError

MAX_CHARS = 20000
CHUNK_CHARS = 300  # 한 번에 읽힐 글(목소리 바꾸기는 약 20초 단위로)
GAP = 0.25  # 묶음 사이 쉼(초)
DEFAULT_VOICE = "st:F1"  # 기본 목소리: 자연스러운 한국어(Supertonic) 여자 1
# 빠르기 다섯 칸 → (Supertonic 속도 배수, 윈도우 음성 Rate -10~10)
SPEEDS = {-2: (0.8, -4), -1: (0.92, -2), 0: (supertonic.SPEED, 0), 1: (1.25, 2), 2: (1.5, 4)}


def _speed(options) -> tuple[float, int]:
    try:
        k = int(float(options.get("rate") or 0))
    except ValueError:
        k = 0
    return SPEEDS[max(-2, min(2, k))]


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """문장 끝·줄 바꿈에서 나눠 limit 글자 안쪽으로 묶는다. 아주 긴 문장은 쉼표·띄어쓰기에서 자른다."""
    pieces = [p.strip() for p in re.split(r"(?<=[.!?。？！…])\s+|\n+", text) if p.strip()]
    out: list[str] = []
    for p in pieces:
        while len(p) > limit:
            cut = p.rfind(",", 0, limit)  # 쉼표에서 먼저, 없으면 띄어쓰기에서
            if cut < limit // 3:
                cut = p.rfind(" ", 0, limit)
            if cut < limit // 3:
                cut = limit - 1
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if out and len(out[-1]) + 1 + len(p) <= limit:
            out[-1] = f"{out[-1]} {p}"
        elif p:
            out.append(p)
    return out


def needed_engines(options) -> list[str]:
    need = ["ffmpeg"]
    if str(options.get("voice") or DEFAULT_VOICE).startswith("st:"):
        need.append("model_supertonic")
    if options.get("voice_model"):
        need.append("model_rvc")
    return need


def synthesize(text: str, options: dict, on_progress=None, check_cancel=None) -> tuple[np.ndarray, int]:
    """글 → (소리, 샘플레이트)"""
    name = str(options.get("voice") or DEFAULT_VOICE)
    natural = name.startswith("st:")
    chunks = split_text(text, supertonic.CHUNK_KO if natural else CHUNK_CHARS)
    if not chunks:
        raise ToolError("tts_empty")
    st_speed, sapi_rate = _speed(options)
    model = None
    bank = None
    if options.get("voice_model"):
        path = voicemodels.path_of(str(options["voice_model"]))
        if path is None:
            raise ToolError("voice_model_missing", "", name=str(options["voice_model"]))
        try:
            model = voice.load_model(path)
        except voice.BadModel as exc:
            raise ToolError(exc.code, exc.detail) from exc
        bank = voicemodels.bank_of(str(options["voice_model"]))  # 인덱스(있으면)
    sr = model.sr if model else (44100 if natural else 16000)
    parts: list[np.ndarray] = []
    for i, chunk in enumerate(chunks):
        if check_cancel:
            check_cancel()
        try:
            if natural:
                wav, wsr = supertonic.speak(chunk, name[3:], st_speed, seed=i)
                if model is not None:
                    wav = resample(wav, wsr, 16000)  # 보이스 모델은 16kHz 를 받는다
            else:
                wav = tts.speak(chunk, name, sapi_rate)
        except RuntimeError as exc:
            raise ToolError("tts_failed", str(exc)) from exc
        if model is not None:
            wav = voice.convert(wav, model, semitones=float(options.get("pitch") or 0), seed=i, bank=bank,
                                index_rate=float(options.get("index_rate", 0.75) or 0))
        parts += [wav, np.zeros(int(sr * GAP), np.float32)]
        if on_progress:
            on_progress((i + 1) / len(chunks))
    audio = np.concatenate(parts[:-1])
    peak = float(np.abs(audio).max(initial=0))
    if peak > 0.95:
        audio = audio * (0.95 / peak)
    return audio.astype(np.float32), sr


def resample(x: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    """간단한 다시 표본화(말소리 분석용). 줄일 때는 먼저 높은 소리를 걸러 겹침을 막는다."""
    if sr_from == sr_to:
        return x
    if sr_to < sr_from:
        k = int(sr_from / sr_to) * 2 + 1
        w = np.hanning(k + 2)[1:-1]
        x = np.convolve(x, w / w.sum(), mode="same")
    n = int(len(x) * sr_to / sr_from)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def save(ctx, audio: np.ndarray, sr: int, out: Path, fmt: str) -> None:
    codec = ["-c:a", "libmp3lame", "-b:a", "192k"] if fmt == "mp3" else ["-c:a", "pcm_s16le"]
    with tempfile.TemporaryDirectory(prefix="mh-tts-") as tmp:
        raw = Path(tmp) / "a.f32"
        audio.tofile(raw)
        media.run_ffmpeg(ctx, ["-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", str(raw), *codec, str(out)],
                         len(audio) / sr, (0.95, 1.0), "tts_saving")


def run(ctx, inputs, options):
    text = str(options.get("text") or "")
    src = Path(inputs[0]) if inputs else None
    if src is not None:
        text = textenc.read(src.read_bytes()).text
    text = text.strip()
    if not text:
        raise ToolError("tts_empty")
    if len(text) > MAX_CHARS:
        raise ToolError("tts_too_long", "", count=len(text), max=MAX_CHARS)
    fmt = options.get("format", "mp3")
    ctx.progress(0.01, "tts_reading")
    audio, sr = synthesize(text, options, lambda f: ctx.progress(0.02 + 0.9 * f, "tts_reading"), ctx.check_cancel)
    if src is not None:
        out = ctx.new_output(src, ext=fmt)
    else:
        folder = ctx.new_output_dir()
        head = re.sub(r'[\/:*?"<>|\s]+', " ", text[:20]).strip()
        out = folder / f"음성 읽기 - {head}.{fmt}"
    save(ctx, audio, sr, out, fmt)
    ctx.note("tts_saved", seconds=round(len(audio) / sr), model=str(options.get("voice_model") or ""))
