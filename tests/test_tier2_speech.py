"""5단계 음성·자막 2차 도구: 자막 자동 생성, 받아쓰기(Whisper small, 내 PC 안에서).

시험 음성: 윈도우 내장 한국어 음성 합성(Microsoft Heami)으로 만든 '한국어 말하기.wav'
("안녕하세요. 오늘은 날씨가 맑습니다." / "내일 아침 아홉 시에 가족 모임이 있습니다.")
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, speech

FIX = Path(__file__).parent / "fixtures" / "media"
need_model = pytest.mark.skipif(engines.find("model_whisper") is None, reason="음성 인식 모델 없음(엔진 받기)")


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def voice(workdir):
    shutil.copy2(FIX / "한국어 말하기.wav", workdir / "회의 녹음 🎙.wav")
    shutil.copy2(FIX / "목소리 녹음.wav", workdir / "삐 소리.wav")
    return workdir


def run(api, tool, inputs, options):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options)
    assert api._queue.wait_all(900)
    return [j for j in api.list_jobs() if j["id"] in {x["id"] for x in jobs}]


@need_model
def test_subtitles_split_by_sentence(api, voice):
    [job] = run(api, "subtitle_generate", [voice / "회의 녹음 🎙.wav"], {"language": "ko"})
    assert job["state"] == "done", job["error"]
    srt = Path(job["outputs"][0])
    assert srt.name == "회의 녹음 🎙_자막.srt"
    cues = speech.parse_srt(srt.read_text(encoding="utf-8-sig"))
    assert len(cues) >= 3
    text = " ".join(c.text for c in cues)
    assert "안녕하세요" in text and "가족 모임" in text
    assert all(c.end > c.start for c in cues) and cues[0].start < 1.0


@need_model
@pytest.mark.parametrize("fmt", ["txt", "docx"])
def test_transcribe(api, voice, fmt):
    [job] = run(api, "transcribe", [voice / "회의 녹음 🎙.wav"], {"format": fmt, "timestamps": True})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    if fmt == "txt":
        text = out.read_text(encoding="utf-8-sig")
    else:
        from docx import Document

        text = "\n".join(p.text for p in Document(out).paragraphs)
    assert text.count("[00:0") >= 1 and "가족 모임" in text


@need_model
def test_no_speech(api, voice):
    [job] = run(api, "subtitle_generate", [voice / "삐 소리.wav"], {"language": "ko"})
    assert job["state"] == "failed" and job["error"]["code"] == "no_speech"


def test_srt_roundtrip_and_save(api, tmp_path):
    cues = [speech.Cue(0, 1.5, "첫 줄"), speech.Cue(61.25, 3725.5, "두 번째\n줄")]
    text = speech.to_srt(cues)
    assert "00:01:01,250 --> 01:02:05,500" in text
    assert speech.parse_srt(text) == cues
    srt = tmp_path / "자막.srt"
    srt.write_text(text, encoding="utf-8-sig")
    got = api.read_srt(str(srt))
    got[0]["text"] = "고친 줄"
    assert api.save_srt(str(srt), got)
    assert speech.parse_srt(srt.read_text(encoding="utf-8-sig"))[0].text == "고친 줄"
    assert api.save_srt(str(tmp_path / "없음.srt"), got) is False


def test_device_is_cpu_or_cuda():
    assert speech.device() in ("cpu", "cuda")


@need_model
def test_long_video_accurate_is_fast_moves_and_cancels(api, voice):
    """4분짜리(말+배경음악)를 정확하게: 진행률이 1%에 멈춰 있지 않고, 인식 도중 취소하면 곧바로 멈춘다."""
    import time

    long = voice / "유튜브 영상 4분.wav"
    engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-y", "-stream_loop", "29", "-i", str(voice / "회의 녹음 🎙.wav"),
        "-stream_loop", "-1", "-i", str(FIX / "노래 샘플.mp3"),
        "-filter_complex", "[1:a]volume=0.25[m];[0:a][m]amix=inputs=2:duration=first", "-t", "240", str(long),
    ], timeout=120)
    api.clear_finished()
    [job] = api.run_tool("subtitle_generate", [str(long)], {"language": "ko", "accuracy": "accurate"})
    # 첫 묶음 결과가 나오기 전(이 PC에서 한가할 때 15초쯤)에도 진행률이 여러 번 올라 3%를 넘어야 한다.
    # 몇 초 만에 넘는지는 재지 않는다: 다른 시험과 동시에 돌면 준비(모델·소리 꺼내기·말 알아보기)가 몇 배 느려진다
    seen = []
    deadline = time.time() + 60
    while time.time() < deadline:
        [now] = [j for j in api.list_jobs() if j["id"] == job["id"]]
        assert now["state"] in ("queued", "running"), now
        seen.append(now["progress"])
        if seen[-1] > 0.03 and len(set(seen)) >= 3:
            break
        time.sleep(0.25)
    assert seen[-1] > 0.03 and len(set(seen)) >= 3, seen  # 기다리는 동안에도 진행률이 움직임(1%에 멈춰 있지 않음)
    asked = time.time()
    api.cancel_job(job["id"])
    assert api._queue.wait_all(30)
    took = time.time() - asked
    [done] = [j for j in api.list_jobs() if j["id"] == job["id"]]
    assert done["state"] == "canceled" and took < 3, (done["state"], took)
    # 작업은 곧바로 멈추고, 뒤에서 돌던 인식도 하던 묶음만 마치고 끝난다(아래 속도 재기에 끼어들지 않게 기다림)
    import threading

    gone = time.time() + 120
    while any(t.name == "stt" for t in threading.enumerate()) and time.time() < gone:
        time.sleep(0.25)
    assert not any(t.name == "stt" for t in threading.enumerate())

    # 처음부터 끝까지: 예전(한 조각씩)보다 훨씬 빨라야 한다(이 PC 기준 예전 약 100초)
    started = time.time()
    [job] = run(api, "subtitle_generate", [long], {"language": "ko", "accuracy": "accurate"})
    assert job["state"] == "done", job["error"]
    took = time.time() - started
    assert took < 60, took
    cues = speech.parse_srt(Path(job["outputs"][0]).read_text(encoding="utf-8-sig"))
    assert len(cues) >= 60 and cues[-1].start > 220


def test_gpu_without_cublas_uses_cpu(monkeypatch):
    """그래픽카드는 있는데 cuBLAS 가 없는 PC: 처음부터 CPU를 고른다"""
    import ctranslate2

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(speech, "CUDA_LIBS", ("mh-없는-라이브러리-cublas.dll",))
    assert speech.device() == "cpu"


@need_model
def test_gpu_failure_mid_run_falls_back_to_cpu(api, voice, monkeypatch):
    """GPU로 시작했다가 실제로 돌릴 때 cuBLAS 오류가 나면 CPU로 다시 해서 끝까지 만든다"""
    real = speech._load_pipeline
    calls = []

    class Broken:
        def transcribe(self, *a, **k):
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")

    def fake(force_cpu=False):
        calls.append(force_cpu)
        if not force_cpu:
            speech._device = "cuda"
            return Broken()
        return real(force_cpu=True)

    monkeypatch.setattr(speech, "_load_pipeline", fake)
    [job] = run(api, "transcribe", [voice / "회의 녹음 🎙.wav"], {"format": "txt"})
    assert job["state"] == "done", job["error"]
    assert calls[-1] is True and "가족 모임" in Path(job["outputs"][0]).read_text(encoding="utf-8-sig")


# ---------- 노래(반주가 깔린 소리)·언어 자동 ----------

class _Seg:
    def __init__(self, text, lp=-0.3, cr=1.1):
        self.text, self.avg_logprob, self.compression_ratio = text, lp, cr


def test_music_mode_filters_made_up_lines():
    assert speech._junk(_Seg(" You"))                                # 반주 끝에서 지어낸 말
    assert speech._junk(_Seg("시청해 주셔서 감사합니다."))
    assert speech._junk(_Seg("아 아 아 아 아 아", cr=6.2))           # 되풀이
    assert speech._junk(_Seg("We are now at the end", lp=-1.37))     # 확신 없음
    assert not speech._junk(_Seg("Close your eyes and feel the spring", lp=-0.6))


@need_model
def test_music_clips_only_when_voice_detection_drops_most(voice):
    import numpy as np

    t = np.arange(16000 * 45) / 16000
    chords = sum(np.sin(2 * np.pi * f * t) for f in (220, 277, 330, 440)) * 0.1   # 말 없는 45초 '반주'
    clips = speech.music_clips(chords.astype(np.float32))
    assert clips and all(c["end"] - c["start"] <= speech.MUSIC_WINDOW + 1e-6 for c in clips)
    assert clips[0]["start"] < 1 and clips[-1]["end"] > 44
    talk = speech._decode(voice / "회의 녹음 🎙.wav")
    assert speech.music_clips(np.tile(talk, 3)) is None                   # 말소리는 그대로(말소리 감지)


@need_model
def test_korean_default_switches_to_english_when_clearly_english(api, workdir):
    import wave

    import numpy as np

    from app.core import tts

    if not any(v["lang"].startswith("en") for v in tts.voices()):
        pytest.skip("영어 윈도우 목소리 없음")
    voice_name = next(v["name"] for v in tts.voices() if v["lang"].startswith("en"))
    audio = tts.speak("Good morning everyone. Today we will talk about the weather and the family meeting tomorrow.", voice_name)
    path = workdir / "english talk.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    [job] = run(api, "transcribe", [path], {"format": "txt"})   # 말하는 언어는 기본값 '한국어'
    assert job["state"] == "done", job["error"]
    assert job["note"]["code"] == "stt_language" and job["note"]["params"]["lang"] == "영어"
    text = Path(job["outputs"][0]).read_text(encoding="utf-8-sig").lower()
    assert "weather" in text and "family" in text
