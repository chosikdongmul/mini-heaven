"""마이크 녹음(받아쓰기의 '녹음하고 받아쓰기').

실제 마이크 대신 FFmpeg 가 소리(삐 소리·시험 음성)를 실제 속도로 넘겨주게 바꿔(input_args) 같은 코드로 시험한다.
"""

from __future__ import annotations

import shutil
import struct
import threading
import time
import wave
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, micrec

FIX = Path(__file__).parent / "fixtures" / "media"
need_ff = pytest.mark.skipif(engines.find("ffmpeg") is None, reason="FFmpeg 없음")
need_model = pytest.mark.skipif(engines.find("model_whisper") is None, reason="음성 인식 모델 없음(엔진 받기)")


def test_level():
    assert micrec.level(b"\x00\x00" * 1600) == 0.0
    loud = struct.pack("<1600h", *([20000, -20000] * 800))
    quiet = struct.pack("<1600h", *([100, -100] * 800))
    assert micrec.level(loud) > 0.9 > 0.3 > micrec.level(quiet) > 0.0


def _beep(monkeypatch):
    monkeypatch.setattr(micrec, "input_args", lambda device: ["-re", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000"])


def _wav_frames(path: Path) -> int:
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2)
        return w.getnframes()


@need_ff
def test_pause_stop_and_file_is_readable_while_recording(tmp_path, monkeypatch):
    """일시정지한 동안은 빼고 쓰고, 녹음 중에도(앱이 갑자기 꺼져도) 열리는 WAV 다."""
    _beep(monkeypatch)
    out = tmp_path / "녹음 🎙.wav"
    states: list[tuple[str, float, float]] = []
    result: dict = {}
    thread = threading.Thread(target=lambda: result.update(micrec.record(out, "가짜", lambda *a: states.append(a), lambda: False)))
    thread.start()
    try:
        time.sleep(1.5)
        assert micrec.is_recording()
        assert micrec.toggle_pause() is True
        time.sleep(1.5)
        assert micrec.toggle_pause() is False
        time.sleep(3.5)  # 머리를 고쳐 쓰는 3초가 지나도록
        assert _wav_frames(out) > 16000 * 2  # 녹음 중에도 길이가 맞게 열린다
    finally:
        micrec.request_stop()
        thread.join(10)
    assert not micrec.is_recording() and result["stopped"]
    assert 4.0 < result["seconds"] < 6.0, result  # 6.5초 중 일시정지 1.5초는 빠짐
    assert abs(_wav_frames(out) / 16000 - result["seconds"]) < 0.01
    kinds = {s for s, _, _ in states}
    assert kinds == {"recording", "paused"}
    assert max(lv for s, _, lv in states if s == "recording") > 0.5  # 삐 소리는 크게
    assert all(lv == 0.0 for s, _, lv in states if s == "paused")


@need_ff
def test_cancel_keeps_recording(tmp_path, monkeypatch):
    """취소해도 회의 녹음은 지우지 않는다."""
    _beep(monkeypatch)
    out = tmp_path / "녹음.wav"
    start = time.monotonic()
    result = micrec.record(out, "가짜", lambda *a: None, lambda: time.monotonic() - start > 1.5)
    assert not result["stopped"] and 1.0 < result["seconds"] < 2.5
    assert _wav_frames(out) > 16000


@need_ff
def test_no_sound_is_error(tmp_path, monkeypatch):
    monkeypatch.setattr(micrec, "input_args", lambda device: ["-f", "dshow", "-i", "audio=없는 마이크 🎙"])
    with pytest.raises(micrec.MicError):
        micrec.record(tmp_path / "x.wav", "없는 마이크", lambda *a: None, lambda: False)
    assert not (tmp_path / "x.wav").exists() and not micrec.is_recording()


@need_ff
@need_model
def test_record_then_transcribe(tmp_path, monkeypatch, workdir):
    """[녹음하고 받아쓰기] → [끝내기]: 녹음은 M4A 로 남고, 이어서 받아쓴 글이 나온다."""
    voice = workdir / "회의.wav"
    shutil.copy2(FIX / "한국어 말하기.wav", voice)
    monkeypatch.setattr(micrec, "input_args", lambda device: ["-stream_loop", "-1", "-re", "-i", str(voice)])
    api = Api()
    out_dir = tmp_path / "저장 폴더"
    out_dir.mkdir()
    api.set_settings({"output_mode": "folder", "output_folder": str(out_dir)})
    with pytest.raises(ValueError):
        api.run_tool("transcribe", [], {"format": "txt"})  # 파일도 녹음도 없으면 시작하지 않는다
    [job] = api.run_tool("transcribe", [], {"record": True, "mic": "가짜 마이크", "format": "txt", "timestamps": False})
    deadline = time.time() + 20
    seen = []
    while time.time() < deadline:
        j = next(x for x in api.list_jobs() if x["id"] == job["id"])
        seen.append(j)
        if j["message"] and j["message"]["code"] == "mic_recording" and j["message"]["params"]["time"] >= "00:09":
            break
        time.sleep(0.2)
    assert seen[-1]["message"]["code"] == "mic_recording", seen[-1]
    assert seen[-1]["inputs"][0].endswith(".wav")
    assert api.mic_stop() is True
    assert api._queue.wait_all(240)
    [done] = [j for j in api.list_jobs() if j["id"] == job["id"]]
    assert done["state"] == "done", done["error"]
    m4a = Path(done["inputs"][0])
    assert m4a.suffix == ".m4a" and m4a.parent == out_dir and m4a.name.startswith("녹음 ")
    assert not m4a.with_suffix(".wav").exists()
    assert str(m4a) in done["outputs"]
    [txt] = [Path(p) for p in done["outputs"] if p.endswith(".txt")]
    assert "가족 모임" in txt.read_text(encoding="utf-8-sig")
    assert not done.get("note")  # 끝내기를 눌렀으니 '끊김' 안내 없음
