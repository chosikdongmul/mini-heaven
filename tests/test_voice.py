"""음성 읽기(TTS)와 보이스 모델(RVC). 보이스 모델 시험은 user-models/*.pth 가 있을 때만(저장소에는 넣지 않음)."""

from __future__ import annotations

import io
import os
import pickle
import zipfile
from pathlib import Path

import numpy as np
import pytest

from app.api import Api
from app.core import engines, media, tts, voice, voicemodels

ROOT = Path(__file__).resolve().parents[1]
TINY = Path(__file__).parent / "fixtures" / "voice" / "tiny_torch.pth"
USER_MODELS = sorted((ROOT / "user-models").glob("*.pth"))
need_model = pytest.mark.skipif(not USER_MODELS or engines.find("model_rvc") is None,
                                reason="user-models/*.pth 보이스 모델이나 AI 부품(model_rvc)이 없음")
_KO = [v["name"] for v in tts.voices() if v["lang"].startswith("ko")]
WIN_KO = _KO[0] if _KO else ""
need_ko_voice = pytest.mark.skipif(not _KO, reason="윈도우 한국어 음성 없음")
need_st = pytest.mark.skipif(engines.find("model_supertonic") is None, reason="자연스러운 목소리 모델(Supertonic) 없음")


@pytest.fixture
def api(tmp_path):
    a = Api()
    a.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    return a


def run(api, inputs, options):
    api.clear_finished()
    jobs = api.run_tool("text_speak", [str(p) for p in inputs], options)
    assert api._queue.wait_all(300)
    return next(j for j in api.list_jobs() if j["id"] == jobs[0]["id"])


# ---------- 안전하게 읽기 ----------

def test_safe_loader_reads_tensors():
    d = voice.load_torch(TINY)
    w = d["weight"]
    assert w["a.weight"].dtype == np.float16 and w["a.weight"].tolist() == [[0, 1, 2], [3, 4, 5]]
    assert w["b.bias"].tolist() == [1.5, -2.0]
    assert w["c.t"].tolist() == np.arange(12).reshape(3, 4).T.tolist()  # 전치된(stride) 텐서도
    assert d["config"] == [513, 32, 192, [3, 7, 11]] and d["info"] == "작은 시험 파일"


def _evil_zip(payload) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("m/data.pkl", pickle.dumps(payload))
        z.writestr("m/byteorder", "little")
    return buf.getvalue()


class _Boom:
    def __reduce__(self):
        return (os.system, ("echo 이것이 실행되면 안 됨",))


@pytest.mark.parametrize("payload", [os.system, _Boom(), {"weight": _Boom()}])
def test_safe_loader_refuses_code(payload, tmp_path):
    with pytest.raises(voice.BadModel) as e:
        voice.load_torch(_evil_zip(payload))
    assert e.value.code == "model_unsafe"
    # 보관함에도 들어가지 않는다
    bad = tmp_path / "악성.pth"
    bad.write_bytes(_evil_zip(payload))
    assert voicemodels.add(str(bad))["error"] == "model_unsafe"
    assert not list(voicemodels.folder().glob("악성*"))


def test_not_a_model(tmp_path):
    txt = tmp_path / "그냥 글.pth"
    txt.write_text("모델 아님", encoding="utf-8")
    assert voicemodels.add(str(txt))["error"] == "model_old_format"
    # 설정은 'v2·32k·음높이'라고 적혔지만 가중치 모양이 틀과 다르면 들여놓지 않는다
    assert voicemodels.add(str(TINY))["error"] == "model_mismatch"
    assert not list(voicemodels.folder().glob("tiny*"))


# ---------- 기본 목소리로 읽기 ----------

def test_split_text():
    from app.tools.text_speak import tool  # noqa: PLC0415

    parts = tool.split_text("첫 문장. 둘째 문장!\n\n셋째 " + "아주 긴 말, " * 60 + "끝.", 120)
    assert all(len(p) <= 120 for p in parts) and parts[0].startswith("첫 문장. 둘째 문장!")
    assert "".join(parts).replace(" ", "") == ("첫 문장. 둘째 문장!셋째 " + "아주 긴 말, " * 60 + "끝.").replace(" ", "")


@need_ko_voice
def test_speak_with_windows_voice(api):
    job = run(api, [], {"text": "안녕하세요. \"따옴표\"와 $기호, 그리고 영어 Hello도 읽어요.", "format": "mp3",
                        "voice": WIN_KO})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert out.name.startswith("음성 읽기 - 안녕하세요") and out.suffix == ".mp3"
    assert 2 < media.probe(out)["duration"] < 15


@need_ko_voice
def test_speak_from_cp949_txt(api, tmp_path):
    src = tmp_path / "낭독 원고.txt"
    src.write_bytes("오늘의 일기. 비가 왔다.".encode("cp949"))
    job = run(api, [src], {"format": "wav", "voice": WIN_KO})
    assert job["state"] == "done", job["error"]
    assert Path(job["outputs"][0]).name == "낭독 원고_음성.wav"


def test_errors(api):
    assert run(api, [], {"text": "   "})["error"]["code"] == "tts_empty"
    assert run(api, [], {"text": "가" * 20001})["error"]["code"] == "tts_too_long"
    assert run(api, [], {"text": "안녕", "voice_model": "없는 모델"})["error"]["code"] in ("voice_model_missing", "engine_missing")


# ---------- 보이스 모델 ----------

@need_model
def test_add_model_from_zip_and_convert(api, tmp_path):
    model_file = USER_MODELS[0]
    z = tmp_path / "목소리 모델.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(model_file, f"{model_file.stem}.pth")
        zf.writestr(f"{model_file.stem}.index", b"index")
    r = voicemodels.add(str(z))
    # 가짜 인덱스(b"index")는 못 읽지만 모델은 들어간다
    assert r == {"name": model_file.stem, "has_index": False, "index_error": "index_unsupported"}
    # 다시 넣으면: 모델은 이미 있고, 인덱스를 붙여 보려다 가짜라서 그 이유를 알려 준다
    assert voicemodels.add(str(z))["error"] == "index_unsupported"
    assert [m["name"] for m in api.voice_models()] == [model_file.stem]

    job = run(api, [], {"text": "안녕하세요. 오늘은 날씨가 정말 좋네요.", "voice_model": model_file.stem, "format": "wav"})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    info = media.probe(out)
    model = voice.load_model(voicemodels.path_of(model_file.stem))
    assert info["sample_rate"] == model.sr and 1.5 < info["duration"] < 10

    # 알아들을 수 있는 목소리인지: 음성 인식으로 받아써 본다
    if engines.find("model_whisper") is not None:
        from app.core import speech

        x = np.frombuffer(engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-i", str(out), "-ac", "1",
                                                     "-ar", "16000", "-f", "f32le", "pipe:1"]).stdout, np.float32)
        segs, _ = speech._load().transcribe(x, language="ko", beam_size=5)
        text = "".join(s.text for s in segs).replace(" ", "")
        assert "안녕하세요" in text and "날씨" in text, text

    assert api.voice_model_remove(model_file.stem) == []


@need_model
def test_pitch_shift_moves_pitch():
    model = voice.load_model(USER_MODELS[0])
    sr = 16000
    base = tts.speak("가나다라마바사 아자차카타파하.", "", 0) if any(v["lang"].startswith("ko") for v in tts.voices()) \
        else (0.3 * np.sin(2 * np.pi * 200 * np.arange(sr * 2) / sr)).astype(np.float32)
    meds = []
    for semi in (0, 4):
        out = voice.convert(base, model, semitones=semi)
        x16 = out[:: max(1, model.sr // 16000)] if model.sr % 16000 == 0 else np.interp(
            np.arange(0, len(out), model.sr / 16000), np.arange(len(out)), out).astype(np.float32)
        f0 = voice.pitch(x16)
        meds.append(np.median(f0[f0 > 0]))
    assert 2.5 < 12 * np.log2(meds[1] / meds[0]) < 5.5


# ---------- 자연스러운 목소리(Supertonic) ----------

def _heard(path: Path) -> str:
    from app.core import speech

    x = np.frombuffer(engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-i", str(path), "-ac", "1",
                                                 "-ar", "16000", "-f", "f32le", "pipe:1"]).stdout, np.float32)
    segs, _ = speech._load().transcribe(x, language="ko", beam_size=5)
    return "".join(s.text for s in segs).replace(" ", "")


@need_st
def test_natural_voice_is_default_and_clear(api):
    from app.tools.text_speak import tool

    assert tool.needed_engines({}) == ["ffmpeg", "model_supertonic"]
    job = run(api, [], {"text": "안녕하세요. 내일 아침 아홉 시에 만나요.", "format": "wav"})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert media.probe(out)["sample_rate"] == 44100
    if engines.find("model_whisper") is not None:
        text = _heard(out)
        assert "안녕하세요" in text and "만나요" in text, text


@need_st
def test_all_natural_voices_and_speed():
    from app.core import supertonic

    lengths = {}
    for v in supertonic.VOICES:
        x, sr = supertonic.speak("가족 모임에 늦지 마세요.", v)
        assert sr == 44100 and 0.8 < len(x) / sr < 5 and float(np.abs(x).max()) > 0.05, v
        lengths[v] = len(x)
    slow, _ = supertonic.speak("가족 모임에 늦지 마세요.", "F1", 0.8)
    fast, _ = supertonic.speak("가족 모임에 늦지 마세요.", "F1", 1.5)
    assert len(slow) > lengths["F1"] > len(fast)


def test_resample_keeps_pitch():
    from app.tools.text_speak.tool import resample

    sr = 44100
    x = (0.5 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr)).astype(np.float32)
    y = resample(x, sr, 16000)
    assert abs(len(y) - 16000) <= 1
    f0 = voice.pitch(y) if engines.find("model_rvc") else None
    if f0 is not None:
        assert abs(np.median(f0[f0 > 0]) - 220) < 2


@need_st
@need_model
def test_natural_voice_through_model(api):
    model_file = USER_MODELS[0]
    voicemodels.add(str(model_file))
    try:
        job = run(api, [], {"text": "오늘은 날씨가 정말 좋네요.", "voice": "st:M2", "voice_model": model_file.stem,
                            "pitch": 12, "format": "wav"})
        assert job["state"] == "done", job["error"]
        out = Path(job["outputs"][0])
        assert media.probe(out)["sample_rate"] == voice.load_model(voicemodels.path_of(model_file.stem)).sr
        if engines.find("model_whisper") is not None:
            assert "날씨" in _heard(out)
    finally:
        voicemodels.remove(model_file.stem)


# ---------- 인덱스(발음 특징 묶음) ----------

USER_INDEX = sorted((ROOT / "user-models").glob("*.index"))
need_index = pytest.mark.skipif(not USER_MODELS or not USER_INDEX or engines.find("model_rvc") is None,
                                reason="user-models/*.pth·*.index 가 없음")


def test_index_bad_file(tmp_path):
    bad = tmp_path / "가짜.index"
    bad.write_bytes(b"IwFl" + b"\x00" * 40)
    with pytest.raises(voice.BadModel) as e:
        voice.read_faiss_ivfflat(bad)
    assert e.value.code == "index_unsupported"
    other = tmp_path / "다른.index"
    other.write_bytes(b"IxHN" + b"\x00" * 100)
    with pytest.raises(voice.BadModel):
        voice.read_faiss_ivfflat(other)


def test_retrieve_exact_neighbours():
    rng = np.random.default_rng(0)
    bank = rng.standard_normal((2000, 768)).astype(np.float32)
    q = bank[[5, 77, 1999]] + 1e-3  # 묶음 안의 벡터 바로 옆
    got = voice.retrieve(q, bank)
    assert np.allclose(got, bank[[5, 77, 1999]], atol=2e-2)  # 가장 가까운 것이 압도적으로 섞임


@need_index
def test_index_read_and_attach(tmp_path):
    bank = voice.read_faiss_ivfflat(USER_INDEX[0])
    assert bank.ndim == 2 and bank.shape[1] == 768 and len(bank) > 100
    # .pth 와 같은 폴더의 .index 를 함께 넣는다
    folder = tmp_path / "모델 폴더"
    folder.mkdir()
    (folder / "목소리.pth").write_bytes(USER_MODELS[0].read_bytes())
    (folder / "목소리.index").write_bytes(USER_INDEX[0].read_bytes())
    r = voicemodels.add(str(folder / "목소리.pth"))
    assert r == {"name": "목소리", "has_index": True}
    assert voicemodels.listing()[0]["has_index"] is True
    saved = voicemodels.bank_of("목소리")
    assert saved.shape == bank.shape and np.allclose(saved, bank, atol=1e-2)
    # 인덱스 없이 넣은 모델에 나중에 .index 를 붙인다
    voicemodels.remove("목소리")
    assert not list(voicemodels.folder().glob("목소리*"))
    (folder / "목소리.index").unlink()
    assert voicemodels.add(str(folder / "목소리.pth"))["has_index"] is False
    idx2 = tmp_path / "목소리.index"
    idx2.write_bytes(USER_INDEX[0].read_bytes())
    assert voicemodels.add(str(idx2)) == {"name": "목소리", "has_index": True, "index_added": True}
    voicemodels.remove("목소리")


@need_index
def test_index_changes_voice_but_keeps_words(api):
    bank = voice.read_faiss_ivfflat(USER_INDEX[0])
    model = voice.load_model(USER_MODELS[0])
    base = tts.speak("오늘은 날씨가 정말 좋네요.", WIN_KO, 0) if WIN_KO else None
    if base is None:
        pytest.skip("윈도우 한국어 음성 없음")
    a = voice.convert(base, model, seed=0)
    b = voice.convert(base, model, seed=0, bank=bank, index_rate=0.75)
    n = min(len(a), len(b))
    change = 10 * np.log10(np.sum(a[:n] ** 2) / np.sum((a[:n] - b[:n]) ** 2))
    assert change < 25  # 잡음만 다를 때(약 33dB)보다 분명히 달라진다
    if engines.find("model_whisper") is not None:
        from app.core import speech

        from app.tools.text_speak.tool import resample

        segs, _ = speech._load().transcribe(resample(b, model.sr, 16000), language="ko", beam_size=5)
        assert "날씨" in "".join(s.text for s in segs)
