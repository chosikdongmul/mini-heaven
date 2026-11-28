"""6단계 화면 녹화. 실제 화면을 2초쯤 찍어 보고, 결과는 시험이 끝나면 지운다(화면 내용이 남지 않게)."""

from __future__ import annotations

import shutil
import threading
import time
from pathlib import Path

import pytest

from app.api import Api
from app.core import capture, media, recorder


@pytest.fixture
def api(tmp_path):
    a = Api()
    a.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    yield a
    shutil.rmtree(tmp_path / "결과", ignore_errors=True)


def record(api, options, seconds=2.0, stop="stop"):
    api.clear_finished()
    [job] = api.run_tool("screen_record", [], {"review": False, "ready": False, **options})
    deadline = time.time() + 15
    while time.time() < deadline and not recorder.live.is_set():
        if api.list_jobs()[0]["state"] in ("failed", "done"):
            break
        time.sleep(0.05)
    time.sleep(seconds)
    if stop == "stop":
        assert api.record_stop()
    elif stop == "cancel":
        api.cancel_job(job["id"])
    assert api._queue.wait_all(60)
    return next(j for j in api.list_jobs() if j["id"] == job["id"])


def test_full_screen_mp4(api):
    job = record(api, {"target": "full", "format": "mp4"})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert out.suffix == ".mp4" and out.name.startswith("화면 녹화 ")
    info = media.probe(out)
    assert 1.0 < info["duration"] < 4 and info["width"] == recorder.primary_size()[0]  # 화면 배율과 상관없이 실제 픽셀
    assert not list(out.parent.glob("*.mkv"))  # 녹화용 MKV는 지움
    assert job["note"]["code"] == "rec_saved" and job["note"]["params"]["encoder"]
    assert not recorder.is_recording()


def test_region_gif(api):
    job = record(api, {"target": "region", "region": "40,60,321,201", "format": "gif"})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert out.suffix == ".gif"
    from PIL import Image

    with Image.open(out) as im:
        assert im.size == (320, 200) and im.n_frames > 5


def test_window(api):
    wins = [w for w in capture.windows() if w["hwnd"]]
    if not wins:
        pytest.skip("녹화할 창이 없음")
    job = record(api, {"target": "window", "hwnd": str(wins[0]["hwnd"]), "format": "mp4"})
    assert job["state"] == "done", job["error"]
    info = media.probe(Path(job["outputs"][0]))
    assert info["width"] % 2 == 0 and info["height"] % 2 == 0


def test_cancel_discards(api, tmp_path):
    job = record(api, {"target": "full"}, seconds=1.0, stop="cancel")
    assert job["state"] == "canceled" and not job["outputs"]
    assert not any((tmp_path / "결과").rglob("*.mkv")) and not any((tmp_path / "결과").rglob("*.mp4"))
    assert not recorder.is_recording()


def test_errors(api):
    for options, code in (({"target": "region", "region": ""}, "record_no_region"),
                          ({"target": "region", "region": "0,0,5,5"}, "record_no_region"),
                          ({"target": "window", "hwnd": "123456789"}, "record_no_window")):
        api.clear_finished()
        [job] = api.run_tool("screen_record", [], options)
        assert api._queue.wait_all(20)
        job = next(j for j in api.list_jobs() if j["id"] == job["id"])
        assert job["error"]["code"] == code
    assert not recorder.is_recording()
    assert api.record_stop() is False  # 녹화 중이 아니면 아무 일 없음


def test_prepare_lists(api):
    p = api.record_prepare()
    assert p["encoder"]["id"] in {e[0] for e in recorder.ENCODERS}
    assert isinstance(p["mics"], list) and isinstance(p["windows"], list)


def test_source_filters():
    assert recorder.source_filter(recorder.Target("full"), 30) == "ddagrab=output_idx=0:framerate=30:draw_mouse=1"
    region = recorder.source_filter(recorder.Target("region", box=(10, 20, 641, 361)), 15)
    assert region.endswith(":offset_x=10:offset_y=20:video_size=640x360")
    assert recorder.source_filter(recorder.Target("window", hwnd=77), 60).startswith("gfxcapture=hwnd=77:max_framerate=60")


def test_hotkey_key_is_configurable():
    hit = threading.Event()
    hk = capture.Hotkey(hit.set, key="R")
    assert hk.key == "R"


# ---------- 보컬 분리 ----------

import subprocess  # noqa: E402

import numpy as np  # noqa: E402

from app.core import engines, separate  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "media"
need_mdx = pytest.mark.skipif(engines.find("model_mdx") is None, reason="보컬 분리 모델 없음(엔진 받기)")


def _pcm(args):
    out = subprocess.run([str(engines.require("ffmpeg")), "-hide_banner", "-loglevel", "error", *args,
                          "-ac", "2", "-ar", "44100", "-f", "f32le", "pipe:1"], capture_output=True).stdout
    return np.frombuffer(out, np.float32).reshape(-1, 2).T.copy()


def _sdr(ref, est):
    return 10 * np.log10(np.sum(ref ** 2) / max(np.sum((ref - est) ** 2), 1e-12))


@pytest.fixture(scope="module")
def song(tmp_path_factory):
    """말소리(TTS)를 '노래', 화음·베이스·북소리를 반주로 섞은 곡"""
    voice = _pcm(["-i", str(FIX / "한국어 말하기.wav")]) * 0.8
    dur = voice.shape[1] / 44100
    music = _pcm(["-f", "lavfi", "-i",
                  f"aevalsrc='0.12*sin(2*PI*261.6*t)+0.10*sin(2*PI*329.6*t)+0.09*sin(2*PI*392*t)+0.15*sin(2*PI*65.4*t)"
                  f"+0.25*(random(0)-0.5)*exp(-30*mod(t,0.5))':s=44100:d={dur:.3f}"])[:, :voice.shape[1]]
    folder = tmp_path_factory.mktemp("노래")
    path = folder / "우리 노래 🎤.wav"
    raw = folder / "mix.f32"
    np.ascontiguousarray((voice + music).T).tofile(raw)
    subprocess.run([str(engines.require("ffmpeg")), "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ar", "44100",
                    "-ac", "2", "-i", str(raw), str(path)], check=True)
    return path, voice, music


def test_stft_roundtrip():
    x = np.random.default_rng(1).standard_normal((2, separate.CHUNK)).astype(np.float32)
    assert np.abs(separate.istft(separate.stft(x), separate.CHUNK) - x).max() < 1e-5
    assert separate._to_model(x).shape == (1, 4, separate.DIM_F, separate.DIM_T)


@need_mdx
def test_separation_quality(song):
    _path, voice, music = song
    inst, vocals = separate.split(voice + music)
    assert _sdr(voice, vocals) > 15 and _sdr(music, inst) > 20  # 섞인 채로는 목소리 -7.7dB


@need_mdx
def test_tool_outputs(api, song):
    path, voice, _music = song
    api.clear_finished()
    [job] = api.run_tool("vocal_separate", [str(path)], {"stems": "both", "format": "wav"})
    assert api._queue.wait_all(300)
    job = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert job["state"] == "done", job["error"]
    names = sorted(Path(o).name for o in job["outputs"])
    assert names == ["우리 노래 🎤_목소리.wav", "우리 노래 🎤_반주.wav"]
    vocals = _pcm(["-i", next(o for o in job["outputs"] if "목소리" in o)])
    n = min(vocals.shape[1], voice.shape[1])
    corr = np.corrcoef(vocals[0, :n], voice[0, :n])[0, 1]
    assert corr > 0.95  # 나온 목소리가 원래 목소리와 거의 같다


@need_mdx
def test_video_and_single_stem(api):
    api.clear_finished()
    [job] = api.run_tool("vocal_separate", [str(FIX / "가족 여행 🎉.mp4")], {"stems": "inst", "format": "mp3"})
    assert api._queue.wait_all(300)
    job = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert job["state"] == "done", job["error"]
    assert [Path(o).name for o in job["outputs"]] == ["가족 여행 🎉_반주.mp3"]
    assert media.probe(Path(job["outputs"][0]))["has_audio"]


@need_mdx
def test_silent_video_fails_clearly(api):
    api.clear_finished()
    [job] = api.run_tool("vocal_separate", [str(FIX / "소리 없는 영상.mp4")], {})
    assert api._queue.wait_all(60)
    assert api.list_jobs()[0]["error"]["code"] == "no_audio"



def _review_and(api, action, start=0.0, end=None, seconds=3.0):
    """확인 창을 쓰는 녹화: 끝내면 확인을 기다리고(rec_review), 화면처럼 결정을 보낸다"""
    api.clear_finished()
    [job] = api.run_tool("screen_record", [], {"target": "full", "format": "mp4", "ready": False})
    deadline = time.time() + 15
    while time.time() < deadline and not recorder.live.is_set():
        time.sleep(0.05)
    time.sleep(seconds)
    assert api.record_stop()
    msg = None
    deadline = time.time() + 30
    while time.time() < deadline:
        j = next(j for j in api.list_jobs() if j["id"] == job["id"])
        if (j["message"] or {}).get("code") == "rec_review":
            msg = j["message"]["params"]
            break
        time.sleep(0.1)
    assert msg and Path(msg["path"]).is_file() and msg["duration"] > 1 and msg["width"] > 0
    assert not j["outputs"]  # 아직 저장 안 함
    assert api.record_review(job["id"], action, start, end if end is not None else msg["duration"])
    assert api._queue.wait_all(60)
    assert not Path(msg["path"]).exists()  # 확인용 파일은 지움
    return next(j for j in api.list_jobs() if j["id"] == job["id"])


def test_review_trim_and_save(api):
    job = _review_and(api, "save", 0.5, 2.0)
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert abs(media.probe(out)["duration"] - 1.5) < 0.35  # 앞 0.5초·뒤를 잘라 1.5초
    assert job["note"]["code"] == "rec_saved"


def test_review_discard_and_again(api):
    for action, note in (("discard", "rec_discarded"), ("again", "rec_again")):
        job = _review_and(api, action, seconds=1.5)
        assert job["state"] == "done" and not job["outputs"] and job["note"]["code"] == note
    assert api.record_review("없는 작업", "save", 0, 1) is False



def test_region_on_other_monitor_uses_gfxcapture(tmp_path):
    """다른 모니터의 영역은 gfxcapture(그 모니터 + 잘라 내기)로 찍는다. 모니터가 하나뿐이라 주 모니터로 같은 길을 시험"""
    import ctypes

    mons = capture.monitors()
    prim = next(m for m in mons if m["primary"])
    ctypes.windll.user32.MonitorFromPoint.restype = ctypes.c_void_p

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    hmon = ctypes.windll.user32.MonitorFromPoint(POINT(1, 1), 2)
    target = recorder.Target("region", box=(100, 80, 401, 301), monitor={**prim, "hmonitor": int(hmon)})
    assert "gfxcapture=hmonitor=" in recorder.source_filter(target, 30)
    out = tmp_path / "다른 모니터.mkv"
    rec = recorder.Recording(target, out, fps=30, size_hint=(400, 300))
    deadline = time.time() + 15  # 실제 녹화처럼 첫 장면이 올 때까지 기다린 뒤(gfxcapture 는 시작이 느릴 때가 있다)
    while rec.frames == 0 and rec.alive() and time.time() < deadline:
        time.sleep(0.1)
    time.sleep(2.0)
    rec.stop()
    info = media.probe(out)
    assert (info["width"], info["height"]) == (400, 300), rec.error_text


def test_ready_waits_for_start_and_cancel(api):
    """고른 뒤 바로 찍지 않고 '녹화 시작'을 기다린다. 준비 중 끝내기는 취소(아무것도 저장 안 함)"""
    api.clear_finished()
    [job] = api.run_tool("screen_record", [], {"target": "full", "format": "mp4", "review": False})
    deadline = time.time() + 15
    while time.time() < deadline:
        j = next(j for j in api.list_jobs() if j["id"] == job["id"])
        if (j["message"] or {}).get("code") == "rec_ready":
            break
        time.sleep(0.1)
    assert (j["message"] or {}).get("code") == "rec_ready"
    time.sleep(1.0)
    assert not recorder.live.is_set()  # 아직 안 찍음
    assert api.record_stop()  # 준비 중 끝내기 = 취소
    assert api._queue.wait_all(30)
    j = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert j["state"] == "canceled" and not j["outputs"]
    assert not recorder.is_recording()


def test_ready_then_start_with_countdown(api):
    api.clear_finished()
    [job] = api.run_tool("screen_record", [], {"target": "full", "format": "mp4", "review": False})
    deadline = time.time() + 15
    while time.time() < deadline and (next(j for j in api.list_jobs() if j["id"] == job["id"])["message"] or {}).get("code") != "rec_ready":
        time.sleep(0.1)
    t0 = time.time()
    assert api.record_start()
    while not recorder.live.is_set() and time.time() - t0 < 15:
        time.sleep(0.05)
    assert time.time() - t0 >= 2.8  # 3·2·1 뒤에 시작
    time.sleep(1.5)
    assert api.record_stop()
    assert api._queue.wait_all(60)
    j = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert j["state"] == "done", j["error"]
    assert 1.0 < media.probe(Path(j["outputs"][0]))["duration"] < 3.5


def test_save_while_preview_is_open(api):
    """긴 녹화를 확인 창에서 재생하는 중(확인용 파일이 열려 있음)에 [저장]을 눌러도 실패하지 않는다(0.7.0 에서 실패하던 문제)"""
    api.clear_finished()
    [job] = api.run_tool("screen_record", [], {"target": "full", "format": "mp4", "ready": False})
    deadline = time.time() + 15
    while time.time() < deadline and not recorder.live.is_set():
        time.sleep(0.05)
    time.sleep(2.0)
    assert api.record_stop()
    msg = None
    deadline = time.time() + 30
    while time.time() < deadline and not msg:
        j = next(j for j in api.list_jobs() if j["id"] == job["id"])
        if (j["message"] or {}).get("code") == "rec_review":
            msg = j["message"]["params"]
        time.sleep(0.1)
    with open(msg["path"], "rb") as playing:  # 화면이 아직 읽는 중
        playing.read(4096)
        assert api.record_review(job["id"], "save", 0, msg["duration"])
        assert api._queue.wait_all(60)
    j = next(j for j in api.list_jobs() if j["id"] == job["id"])
    assert j["state"] == "done", j["error"]
    assert Path(j["outputs"][0]).stat().st_size > 0


def test_failure_is_logged(api, capsys):
    """작업이 실패하면 앱 기록(설치본은 logs\app.log)에 도구·오류·자세한 내용이 남는다"""
    api.clear_finished()
    api.run_tool("screen_record", [], {"target": "region", "region": "", "ready": False})
    assert api._queue.wait_all(20)
    err = capsys.readouterr().err
    assert "작업 실패 screen_record" in err and "record_no_region" in err
