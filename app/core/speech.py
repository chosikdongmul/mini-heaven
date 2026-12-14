"""음성 인식(faster-whisper, 내 PC 안에서). 자막 자동 생성·받아쓰기가 함께 쓴다.

- 모델: Whisper small(처음 쓸 때 받기, engines/models/whisper-small)
- NVIDIA 그래픽카드(CUDA)가 있으면 GPU, 없으면 CPU(int8)로 돈다.
- 빠름: 빔 1개, 정확: 빔 5개
- 말소리 구간(VAD)을 30초 조각으로 나눠 여러 조각을 한꺼번에 처리한다(BatchedInferencePipeline).
  한 조각씩 차례로 듣던 방식보다 4분짜리 기준 5배쯤 빠르고, 앞 문장에 끌려 같은 말을 되풀이하는 일도 줄어든다.
- 노래처럼 반주가 깔린 소리는 말소리 감지(VAD)가 대부분을 '말 아님'으로 버린다(4분 노래에서 5초만 남음).
  소리가 나는 시간에 비해 말소리가 너무 적게 잡히면 '노래 모드'로: 감지 없이 소리 나는 곳을 20초씩 듣고,
  되풀이(아 아 아…)·확신 없는 줄·흔한 헛말(you, 시청해 주셔서 감사합니다)은 뺀다.
- '한국어'(기본값)를 골랐는데 소리가 분명히 다른 말이면 그 말로 받아쓴다(영어 노래가 엉뚱한 한국어 문장이 되지 않게).
- 인식은 따로 도는 스레드에서 하고, 작업 스레드는 짧게 기다리며 취소를 살핀다(인식 도중에도 바로 취소).
  결과가 조각 묶음 단위로 나와서 그사이에는 걸린 시간으로 진행률을 조금씩 채운다.
"""

from __future__ import annotations

import math
import os
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import engines
from .jobs import ToolError

_model = None
_pipeline = None
_device = "cpu"
BATCH = 4  # 한 번에 처리할 30초 조각 수(메모리와 진행률 갱신 간격의 균형)
CHUNK_SECONDS = 30
_lock = threading.Lock()


@dataclass
class Cue:
    start: float
    end: float
    text: str
    speaker: int | None = None   # 말한 사람 나누기를 켰을 때 0, 1, 2 … (처음 말한 순서)


SPEAKER_LABEL = "사람{n}"     # 결과에 쓰는 이름(나중에 실제 이름으로 바꿀 수 있음)


def speaker_label(n: int | None) -> str:
    return SPEAKER_LABEL.format(n=n + 1) if n is not None else ""


class _Scaled:
    """진행률을 [lo, hi] 사이로 줄여 넘기는 작업 문맥(받아쓰기 뒤에 사람 나누기가 이어질 때)"""

    def __init__(self, ctx, lo: float, hi: float) -> None:
        self._ctx, self._lo, self._hi = ctx, lo, hi

    @property
    def cancelled(self) -> bool:
        return self._ctx.cancelled

    def progress(self, fraction: float, message: str | None = None, **params) -> None:
        self._ctx.progress(self._lo + (self._hi - self._lo) * fraction, message, **params)

    def note(self, code: str, **params) -> None:
        self._ctx.note(code, **params)


_diarizer = None


def _diarize_models():
    global _diarizer
    with _lock:
        if _diarizer is None:
            from . import diarize

            folder = engines.require("model_diarize").parent
            _diarizer = diarize.Models(folder / "segmentation.onnx", folder / "embedding.onnx")
        return _diarizer


def assign_speakers(cues: list[Cue], turns) -> None:
    """자막 줄마다 가장 많이 겹친 사람. 겹친 사람이 없으면 시간이 가장 가까운 사람."""
    for c in cues:
        best, score = None, 0.0
        for t in turns:
            o = min(c.end, t.end) - max(c.start, t.start)
            if o > score:
                best, score = t.speaker, o
        if best is None and turns:
            mid = (c.start + c.end) / 2
            best = min(turns, key=lambda t: 0 if t.start <= mid <= t.end else min(abs(mid - t.start), abs(mid - t.end))).speaker
        c.speaker = best


CUDA_LIBS = ("cublas64_12.dll", "cublasLt64_12.dll")  # cuDNN 은 ctranslate2 에 들어 있고, cuBLAS 는 PC에 따로 깔려 있어야 한다


def _cuda_libs_ok() -> bool:
    """NVIDIA 그래픽카드가 있어도 CUDA 도구(cuBLAS)가 안 깔린 PC가 많다. 그러면 모델은 열려도 실제로 돌릴 때
    'Library cublas64_12.dll is not found' 로 실패하므로, 미리 열어 보고 없으면 CPU를 쓴다."""
    import ctypes

    for name in CUDA_LIBS:
        try:
            ctypes.WinDLL(name)
        except OSError:
            return False
    return True


def device() -> str:
    try:
        import ctranslate2

        return "cuda" if ctranslate2.get_cuda_device_count() > 0 and _cuda_libs_ok() else "cpu"
    except Exception:
        return "cpu"


def _load(force_cpu: bool = False):
    global _model, _pipeline, _device
    with _lock:
        if force_cpu and _device != "cpu":
            _model = _pipeline = None
        if _model is None:
            from faster_whisper import WhisperModel

            folder = engines.require("model_whisper").parent
            threads = max(1, (os.cpu_count() or 2) - 1)
            want = "cpu" if force_cpu else device()
            try:
                _model = WhisperModel(str(folder), device=want, compute_type="int8_float16" if want == "cuda" else "int8",
                                      cpu_threads=threads)
                _device = want
            except Exception:
                # GPU용 라이브러리(cuDNN 등)가 없으면 CPU로
                _model = WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=threads)
                _device = "cpu"
            _pipeline = None
        return _model


def _load_pipeline(force_cpu: bool = False):
    global _pipeline
    model = _load(force_cpu)
    with _lock:
        if _pipeline is None:
            from faster_whisper import BatchedInferencePipeline

            _pipeline = BatchedInferencePipeline(model)
        return _pipeline


def _gpu_library_error(exc: Exception) -> bool:
    """그래픽카드용 라이브러리(cuBLAS·cuDNN)가 없어 실제로 돌릴 때 실패한 경우"""
    text = str(exc).lower()
    return _device == "cuda" and any(k in text for k in ("cublas", "cudnn", "cuda", "dll"))


def _decode(src: Path):
    """FFmpeg로 16kHz 모노 소리를 꺼낸다(Whisper 입력). 영상도 소리만."""
    import numpy as np

    from . import media

    info = media.probe(src)  # 미디어가 아니면 not_media
    if not info["has_audio"]:
        raise ToolError("no_audio")
    out = engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-i", str(src), "-map", "0:a:0",
                                     "-ac", "1", "-ar", "16000", "-f", "s16le", "-c:a", "pcm_s16le", "pipe:1"], timeout=3600)
    if out.returncode != 0 or not out.stdout:
        raise ToolError("not_media", (out.stderr or b"").decode("utf-8", "replace")[-300:], name=src.name)
    return np.frombuffer(out.stdout[: len(out.stdout) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0


MUSIC_WINDOW = 20           # 노래 모드 조각 길이(초). 30초면 조각 앞부분만 쓰고 넘어가는 일이 잦다(4분 노래에서 받아쓴 말 74 → 148)
MUSIC_LINE_SECONDS = 10.0   # 노래는 느리게 불러서 자막 한 줄을 더 길게(가사 한 줄이 반으로 잘리지 않게)
MUSIC_SPEECH_RATIO = 0.35   # 소리 나는 시간 중 말소리로 잡힌 몫이 이보다 적으면 노래 모드
LOUD_DB = -45.0             # 0.5초 구간의 소리 크기가 이보다 크면 '소리 나는 곳'
HALLUCINATIONS = {          # 반주·조용한 곳에서 Whisper 가 지어내는 흔한 말
    "you", "thank you", "thanks for watching", "thank you for watching", "thank you so much for watching",
    "please subscribe", "bye", "시청해 주셔서 감사합니다", "시청해주셔서 감사합니다", "구독과 좋아요 부탁드립니다",
    "다음 주에 또 만나요", "다음 영상에서 만나요", "감사합니다",
}
LANG_NAMES = {"en": "영어", "ja": "일본어", "zh": "중국어", "es": "스페인어", "fr": "프랑스어", "de": "독일어",
              "ru": "러시아어", "vi": "베트남어", "th": "태국어", "id": "인도네시아어", "pt": "포르투갈어", "it": "이탈리아어"}


def _loud_spans(audio) -> list[tuple[float, float]]:
    """소리가 나는 구간들(0.5초 단위, 2초 안의 끊김은 이어 붙임)"""
    import numpy as np

    n = len(audio) // 8000
    if n == 0:
        return []
    fr = audio[: n * 8000].reshape(n, 8000)
    loud = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9) > LOUD_DB
    spans: list[list[float]] = []
    for i, on in enumerate(loud):
        if not on:
            continue
        t = i * 0.5
        if spans and t - spans[-1][1] <= 2.0:
            spans[-1][1] = t + 0.5
        else:
            spans.append([t, t + 0.5])
    return [(a, b) for a, b in spans]


def music_clips(audio) -> list[dict] | None:
    """반주가 깔려 말소리 감지가 대부분을 버리는 소리면, 소리 나는 곳을 MUSIC_WINDOW 초 조각으로 나눈 목록. 아니면 None."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    spans = _loud_spans(audio)
    loud = sum(b - a for a, b in spans)
    if loud < 10:
        return None
    speech = sum(t["end"] - t["start"] for t in get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=500))) / 16000
    if speech >= MUSIC_SPEECH_RATIO * loud:
        return None
    end = len(audio) / 16000
    clips = []
    for a, b in spans:
        while a < b - 0.5:
            clips.append({"start": float(a), "end": float(min(a + MUSIC_WINDOW, b, end))})
            a += MUSIC_WINDOW
    return clips


def _junk(seg) -> bool:
    """노래 모드에서 뺄 줄: 같은 말 되풀이, 확신이 아주 낮은 줄, 흔한 헛말"""
    text = seg.text.strip().lower().rstrip(".!?。 ")
    return (seg.compression_ratio > 2.4 or seg.avg_logprob < -1.0 or not text
            or text.replace(",", "").replace("!", "") in HALLUCINATIONS)


def _pick_language(language: str, audio, clips) -> str:
    """기본값 '한국어'인데 다른 말로 들리면(그 말 0.6 이상, 한국어 0.15 미만) 그 말. 노래는 확률이 낮게 나와 0.6으로 둔다"""
    if language != "ko":
        return language
    import numpy as np

    sample = audio
    if clips:  # 노래 모드: 소리 나는 곳 앞부분으로
        sample = np.concatenate([audio[int(c["start"] * 16000):int(c["end"] * 16000)] for c in clips[:3]])
    try:
        lang, prob, probs = _load().detect_language(sample, vad_filter=not clips, language_detection_segments=3)
    except Exception:
        return language
    ko = dict(probs).get("ko", 0.0)
    return lang if lang != "ko" and prob >= 0.6 and ko < 0.15 else language


def _creep(done: float, waited: float, step: float, pace: float) -> float:
    """다음 결과가 올 때까지 진행률을 조금씩 채운다(다음 묶음 끝을 넘지 않게, 점점 느리게)."""
    return done + step * 0.9 * (1 - math.exp(-waited / max(pace, 1.0)))


def _run(ctx, audio, language: str, accurate: bool, duration: float, force_cpu: bool = False, clips=None):
    """따로 도는 스레드에서 인식하고, 여기서는 0.25초마다 취소를 살피며 진행률을 낸다. clips: 노래 모드 조각"""
    pipe = _load_pipeline(force_cpu)
    mode = {"vad_filter": False, "clip_timestamps": clips} if clips else {}
    results: queue.Queue = queue.Queue()
    stop = threading.Event()

    def work() -> None:
        # 말소리 찾기·소리 특징 뽑기도 긴 파일이면 몇 초~수십 초 걸린다: 여기(따로 도는 스레드)서 해야
        # 그동안에도 진행률이 움직이고 취소가 바로 된다
        try:
            segments, info = pipe.transcribe(
                audio, language=None if language == "auto" else language, beam_size=5 if accurate else 1,
                batch_size=BATCH, word_timestamps=True, **mode,
            )
        except Exception as exc:  # 소리를 읽을 수 없는 파일
            results.put(("bad", exc))
            return
        results.put(("info", info))
        try:
            if stop.is_set():
                return  # 준비하는 동안 취소됨: 첫 묶음을 시작하지 않는다
            for seg in segments:
                if stop.is_set():
                    return  # 취소됨: 지금 묶음이 끝나면 그만둔다
                results.put(("seg", seg))
            results.put(("end", None))
        except Exception as exc:  # 인식 중 오류는 작업 스레드로 넘긴다
            results.put(("error", exc))

    threading.Thread(target=work, daemon=True, name="stt").start()
    step = min(1.0, BATCH * CHUNK_SECONDS / duration)  # 묶음 하나가 맡는 몫
    started = last_at = time.time()
    pace = 45.0  # 첫 묶음이 걸릴 것 같은 시간(초). 한 번 나오면 실제 걸린 시간으로 바꾼다
    done = 0.0
    cues: list[Cue] = []
    info = None
    try:
        while True:
            if ctx.cancelled:
                raise engines.Cancelled()
            try:
                kind, item = results.get(timeout=0.25)
            except queue.Empty:
                waited = time.time() - last_at
                ctx.progress(0.02 + 0.97 * min(0.99, _creep(done, waited, step, pace)), "stt_listening")
                continue
            if kind == "info":
                info = item
                continue
            if kind == "end":
                break
            if kind == "bad":
                if _gpu_library_error(item) and not force_cpu:
                    return _run(ctx, audio, language, accurate, duration, force_cpu=True, clips=clips)
                raise ToolError("not_media", str(item)[-300:], name="") from item
            if kind == "error":
                if _gpu_library_error(item) and not force_cpu:
                    return _run(ctx, audio, language, accurate, duration, force_cpu=True, clips=clips)
                raise item
            if not (clips and _junk(item)):
                cues.extend(split_segment(item, MUSIC_LINE_SECONDS if clips else MAX_SECONDS))
            now = time.time()
            if item.end / duration > done + 0.001:
                pace = max(5.0, now - last_at) if done > 0 else max(5.0, now - started)
                last_at = now
            done = max(done, min(1.0, item.end / duration))
            ctx.progress(0.02 + 0.97 * min(0.99, done), "stt_listening")
    finally:
        stop.set()
    return cues, info.language


def transcribe(ctx, src: Path, language: str = "auto", accurate: bool = False,
               speakers: str | int | None = None) -> tuple[list[Cue], str]:
    """speakers: None·"off" = 나누지 않음, "auto" = 사람 수도 알아서, 2~ = 그 수로 나눔"""
    split = speakers not in (None, "off", "", 0)
    outer = ctx
    if split:
        ctx = _Scaled(outer, 0.0, 0.75)
    # 인식 전 준비(모델·소리 꺼내기·노래인지 보기·말 알아보기)도 한 단계씩 진행률을 올린다: 1%에 멈춰 보이지 않게
    ctx.progress(0.005, "stt_loading")
    _load_pipeline()
    ctx.progress(0.01, "stt_loading")
    audio = _decode(src)
    ctx.progress(0.013, "stt_listening")
    duration = max(len(audio) / 16000, 0.1)
    clips = music_clips(audio)
    if clips:
        ctx.note("stt_music")
    ctx.progress(0.016, "stt_listening")
    picked = _pick_language(language, audio, clips)
    ctx.progress(0.02, "stt_listening")
    if picked != language:
        ctx.note("stt_language", lang=LANG_NAMES.get(picked, picked), music=bool(clips))
        language = picked
    try:
        cues, lang = _run(ctx, audio, language, accurate, duration, clips=clips)
    except ToolError as exc:
        if exc.code == "not_media":
            raise ToolError("not_media", exc.detail, name=src.name) from exc
        raise
    if not cues:
        raise ToolError("no_speech", "", name=src.name)
    if split:
        from . import diarize

        outer.progress(0.76, "stt_speakers")
        n = None if speakers == "auto" else int(speakers)
        try:
            turns = diarize.diarize(_diarize_models(), audio, n,
                                    on_progress=lambda f: outer.progress(0.76 + 0.23 * f, "stt_speakers"),
                                    cancelled=lambda: outer.cancelled)
        except InterruptedError:
            raise engines.Cancelled() from None
        assign_speakers(cues, turns)
        found = len({c.speaker for c in cues if c.speaker is not None})
        outer.note("stt_speakers_found", n=found)
    return cues, lang


MAX_CHARS = 32   # 자막 한 줄에 너무 많은 글자가 들어가지 않게
MAX_SECONDS = 6.0
SENTENCE_END = (".", "?", "!", "。", "？", "！")


PAUSE = 0.8      # 단어 사이가 이만큼 비면 줄을 바꾼다(노래 가사의 숨 쉬는 곳)


def split_segment(seg, max_seconds: float = MAX_SECONDS) -> list[Cue]:
    """인식 결과 한 덩어리를 자막에 알맞은 길이로 나눈다(문장 끝, 쉬는 곳, 글자 수, 길이 기준).
    끝에 한 낱말만 따로 남으면(길게 끄는 노래의 마지막 낱말 등) 앞 줄에 붙인다."""
    words = getattr(seg, "words", None) or []
    if not words:
        text = seg.text.strip()
        return [Cue(seg.start, seg.end, text)] if text else []
    cues: list[Cue] = []
    buf, start = "", None
    for i, w in enumerate(words):
        if start is None:
            start = w.start
        buf += w.word
        text = buf.strip()
        gap = words[i + 1].start - w.end if i + 1 < len(words) else 0.0
        if text.endswith(SENTENCE_END) or len(text) >= MAX_CHARS or w.end - start >= max_seconds or gap >= PAUSE:
            cues.append(Cue(start, w.end, text))
            buf, start = "", None
    if buf.strip():
        cues.append(Cue(start if start is not None else seg.start, words[-1].end, buf.strip()))
    merged: list[Cue] = []
    for c in cues:
        prev = merged[-1] if merged else None
        if (prev and " " not in c.text and len(c.text) <= 6 and c.start - prev.end < 0.5
                and not prev.text.endswith(SENTENCE_END) and len(prev.text) + 1 + len(c.text) <= MAX_CHARS + 8):
            merged[-1] = Cue(prev.start, c.end, f"{prev.text} {c.text}")
        else:
            merged.append(c)
    return merged


def _stamp(seconds: float, sep: str = ",") -> str:
    ms = int(round(seconds * 1000))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_srt(cues: list[Cue]) -> str:
    return "\n".join(f"{i}\n{_stamp(c.start)} --> {_stamp(c.end)}\n{c.text}\n" for i, c in enumerate(cues, 1))


def parse_srt(text: str) -> list[Cue]:
    import re

    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.strip().split("\n")
        m = next((re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", l) for l in lines[:2]
                  if "-->" in l), None)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        idx = next(i for i, l in enumerate(lines) if "-->" in l)
        cues.append(Cue(start, end, "\n".join(lines[idx + 1:]).strip()))
    return cues


def clock(seconds: float) -> str:
    """받아쓰기 시간 표시: [01:02] 또는 [1:02:03]"""
    s = int(seconds)
    return f"[{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}]" if s >= 3600 else f"[{s // 60:02d}:{s % 60:02d}]"


# ---------- 결과 파일의 사람 이름 바꾸기 ----------

_LABEL = __import__("re").compile(r"^((?:\[\d{2}:\d{2}(?::\d{2})?\] )?)([^\s:\[\]][^:\n\[\]]{0,29}): ")
_SRT_SKIP = __import__("re").compile(r"^\d+$|^\d{2}:\d{2}:\d{2},\d{3} --> ")


def _units(path: Path) -> list[str]:
    """이름이 붙는 글 덩어리: TXT 는 문단, SRT 는 자막 첫 줄, DOCX 는 제목을 뺀 문단"""
    if path.suffix.lower() == ".docx":
        from docx import Document

        return [p.text for p in Document(path).paragraphs[1:] if p.text.strip()]
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if path.suffix.lower() == ".srt":
        out, first = [], True
        for line in lines:
            if not line.strip():
                first = True
            elif not _SRT_SKIP.match(line) and first:
                out.append(line)
                first = False
        return out
    return [line for line in lines if line.strip()]


def speaker_names(path: Path) -> list[str]:
    """결과 파일에 나온 사람 이름(나온 순서). 거의 모든 덩어리가 '이름: '으로 시작할 때만(사람 나누기를 켠 결과)."""
    units = _units(path)
    found = [m.group(2) for u in units if (m := _LABEL.match(u))]
    if not units or len(found) < 0.8 * len(units):
        return []
    return list(dict.fromkeys(found))


def rename_speakers(path: Path, names: dict[str, str]) -> bool:
    """'사람1' → '홍길동' 처럼 덩어리 앞의 이름만 바꾼다(본문 속 같은 낱말은 그대로)."""
    clean = {}
    for old, new in names.items():
        new = " ".join(str(new).replace(":", " ").split())[:30]
        if new and new != old:
            clean[old] = new
    if not clean:
        return False

    def swap(text: str) -> str:
        m = _LABEL.match(text)
        if m and m.group(2) in clean:
            return m.group(1) + clean[m.group(2)] + ": " + text[m.end():]
        return text

    if path.suffix.lower() == ".docx":
        from docx import Document

        doc = Document(path)
        for p in doc.paragraphs[1:]:
            if p.runs and _LABEL.match(p.text):
                new = swap(p.text)
                p.runs[0].text = new
                for r in p.runs[1:]:
                    r.text = ""
        doc.save(path)
        return True
    text = path.read_text(encoding="utf-8-sig")
    lines = text.split("\n")
    if path.suffix.lower() == ".srt":
        first = True
        for i, line in enumerate(lines):
            if not line.strip():
                first = True
            elif not _SRT_SKIP.match(line.rstrip("\r")) and first:
                lines[i] = swap(line)
                first = False
    else:
        lines = [swap(line) for line in lines]
    path.write_text("\n".join(lines), encoding="utf-8-sig")
    return True
