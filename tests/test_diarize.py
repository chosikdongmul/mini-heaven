"""말한 사람 나누기(화자 구분): fbank·묶기, 가짜 회의(앱의 자연스러운 목소리 3명)로 받아쓰기·자막, 이름 바꾸기."""

from __future__ import annotations

import shutil
import wave
from pathlib import Path

import numpy as np
import pytest

from app.api import Api
from app.core import diarize, engines, speech

need_models = pytest.mark.skipif(
    engines.find("model_diarize") is None or engines.find("model_whisper") is None or engines.find("model_supertonic") is None,
    reason="사람 나누기·음성 인식·목소리 모델 없음",
)
TURNS = [
    ("F1", "안녕하세요. 오늘 회의는 다음 달 출시 일정에 대해 이야기해 보려고 합니다."),
    ("M1", "네, 개발 쪽은 지금 기능은 거의 끝났고 시험만 남았습니다."),
    ("F3", "디자인은 아이콘 몇 개만 더 그리면 될 것 같아요. 다음 주 수요일까지 가능해요."),
    ("M1", "그럼 시험은 목요일부터 시작하면 되겠네요."),
    ("F1", "좋아요. 그럼 출시는 다음 달 둘째 주 월요일로 잡겠습니다."),
    ("M1", "알겠습니다. 저도 시험 결과를 금요일에 공유하겠습니다."),
]


def test_fbank_frames_centered():
    x = np.random.RandomState(0).randn(16000).astype(np.float32) * 0.1
    f = diarize.fbank(x)
    assert f.shape == (100, 80) and np.isfinite(f).all()  # 가장자리를 자르지 않음: 1초 = 100프레임
    assert diarize.fbank(np.zeros(0, np.float32)).shape == (0, 80)


def test_cluster_threshold_and_count():
    rng = np.random.RandomState(1)
    centers = np.linalg.qr(rng.randn(16, 3))[0].T          # 서로 직각인 세 목소리
    emb = np.concatenate([c + 0.05 * rng.randn(10, 16) for c in centers])
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    auto = diarize.cluster(emb)
    assert len(set(auto)) == 3 and all(len(set(auto[k * 10:(k + 1) * 10])) == 1 for k in range(3))
    assert len(set(diarize.cluster(emb, 2))) == 2
    assert list(diarize.cluster(emb[:1])) == [0]


def test_assign_speakers_by_overlap():
    cues = [speech.Cue(0.0, 2.0, "가"), speech.Cue(2.5, 4.0, "나"), speech.Cue(9.0, 9.5, "다")]
    turns = [diarize.Turn(0.0, 2.2, 0), diarize.Turn(2.3, 5.0, 1), diarize.Turn(6.0, 8.5, 1)]
    speech.assign_speakers(cues, turns)
    assert [c.speaker for c in cues] == [0, 1, 1]           # 겹친 데가 없으면 가장 가까운 사람


@pytest.fixture(scope="module")
def meeting(tmp_path_factory):
    """앱의 자연스러운 목소리(Supertonic) 셋이 번갈아 말하는 회의, 차례마다 정답"""
    if engines.find("model_supertonic") is None:
        pytest.skip("목소리 모델 없음")
    from app.core import supertonic

    folder = tmp_path_factory.mktemp("회의")
    pieces, truth, t = [], [], 0.0
    for voice, text in TURNS:
        a, sr = supertonic.speak(text, voice)
        n = int(len(a) * 16000 / sr)
        a16 = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
        pieces += [a16, np.zeros(9600, np.float32)]
        truth.append((voice, t, t + n / 16000))
        t += n / 16000 + 0.6
    path = folder / "주간 회의 🎙.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(np.concatenate(pieces), -1, 1) * 32767).astype(np.int16).tobytes())
    return path, truth


def _right_turns(turns, truth) -> int:
    """정답 차례마다 가장 많이 겹친 사람 → 사람마다 가장 많이 맞은 번호로 맞힌 차례 수(번호는 서로 달라야 함)"""
    picked = []
    for voice, a, b in truth:
        best = max(turns, key=lambda t: min(b, t.end) - max(a, t.start))
        picked.append((voice, best.speaker))
    by_voice: dict[str, list[int]] = {}
    for voice, sp in picked:
        by_voice.setdefault(voice, []).append(sp)
    main = {v: max(set(s), key=s.count) for v, s in by_voice.items()}
    assert len(set(main.values())) == len(main), main     # 세 사람이 서로 다른 번호
    return sum(1 for voice, sp in picked if main[voice] == sp)


@need_models
@pytest.mark.parametrize("n", [None, 3])
def test_diarize_meeting(meeting, n):
    path, truth = meeting
    audio = speech._decode(path)
    turns = diarize.diarize(speech._diarize_models(), audio, n)
    assert len({t.speaker for t in turns}) == 3
    assert _right_turns(turns, truth) >= len(truth) - 1


@need_models
def test_transcribe_with_speakers_and_rename(meeting, tmp_path):
    path, _ = meeting
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    api.clear_finished()
    [job] = api.run_tool("transcribe", [str(path)], {"format": "txt", "speakers": "auto"})
    assert api._queue.wait_all(600)
    job = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert job["state"] == "done", job["error"]
    assert job["note"] == {"code": "stt_speakers_found", "params": {"n": 3}}
    out = Path(job["outputs"][0])
    text = out.read_text(encoding="utf-8-sig")
    assert text.startswith("[00:00] 사람1: 안녕하세요") and "사람2: " in text and "사람3: " in text
    assert api.speaker_names(str(out)) == ["사람1", "사람2", "사람3"]
    assert api.rename_speakers(str(out), {"사람1": "홍길동", "사람3": "박디자인:", "사람2": ""}) is True
    renamed = out.read_text(encoding="utf-8-sig")
    assert renamed.startswith("[00:00] 홍길동: 안녕하세요") and "박디자인: " in renamed and "사람2: " in renamed
    assert api.speaker_names(str(out)) == ["홍길동", "사람2", "박디자인"]


@need_models
def test_subtitles_and_docx_with_speakers(meeting, tmp_path):
    path, _ = meeting
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    for tool, opts in (("subtitle_generate", {"speakers": "3"}), ("transcribe", {"format": "docx", "speakers": "3"})):
        api.clear_finished()
        [job] = api.run_tool(tool, [str(path)], opts)
        assert api._queue.wait_all(600)
        job = next(j for j in api.list_jobs() if j["id"] == job["id"])
        assert job["state"] == "done", job["error"]
        out = Path(job["outputs"][0])
        assert api.speaker_names(str(out)) == ["사람1", "사람2", "사람3"]
        api.rename_speakers(str(out), {"사람2": "이개발"})
        assert api.speaker_names(str(out)) == ["사람1", "이개발", "사람3"]
    cues = speech.parse_srt((tmp_path / "결과" / f"{path.stem}_자막.srt").read_text(encoding="utf-8-sig"))
    assert cues[0].text.startswith("사람1: ")


def test_no_speaker_names_in_plain_transcript(tmp_path):
    plain = tmp_path / "그냥 받아쓰기.txt"
    plain.write_text("[00:00] 안녕하세요. 참고: 오늘은 쉬어요.\n\n[00:05] 내일 봐요.\n", encoding="utf-8-sig")
    assert speech.speaker_names(plain) == []                 # 사람 나누기를 안 켠 결과는 건드리지 않음
    shutil.copy(plain, tmp_path / "b.txt")
    assert speech.rename_speakers(tmp_path / "b.txt", {"사람1": ""}) is False


def test_needed_engines():
    from app.core.registry import Registry

    reg = Registry()
    for tool_id in ("transcribe", "subtitle_generate"):
        mod = reg.get(tool_id).load()
        assert mod.needed_engines({"speakers": "off"}) == ["model_whisper"]
        assert mod.needed_engines({"speakers": "auto"}) == ["model_whisper", "model_diarize"]
