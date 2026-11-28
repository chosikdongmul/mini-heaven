"""받아쓰기 '말한 사람 나누기'를 실제 앱 창에서: 옵션 고르기 → 실행 → 결과 화면에서 이름 바꾸기, 라이트·다크 대비."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pytest

from app.core import engines, paths
from test_window import AUDIT_JS, wait_for

pytestmark = pytest.mark.e2e


def test_rename_speakers_in_real_window(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    if any(engines.find(e) is None for e in ("model_diarize", "model_whisper", "model_supertonic")):
        pytest.skip("모델 없음")
    import wave

    import webview

    from app.api import Api
    from app.core import supertonic
    from app.main import create_window

    src = tmp_path / "회의 녹음.wav"
    pieces = []
    for voice, text in (("F1", "안녕하세요. 오늘은 출시 일정을 이야기해요."), ("M1", "네, 개발은 거의 끝났습니다."),
                        ("F1", "좋아요. 다음 달에 출시해요."), ("M1", "알겠습니다. 시험 결과를 공유할게요.")):
        a, sr = supertonic.speak(text, voice)
        n = int(len(a) * 16000 / sr)
        pieces += [np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a), np.zeros(9600)]
    with wave.open(str(src), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(np.concatenate(pieces), -1, 1) * 32767).astype(np.int16).tobytes())

    out_dir = tmp_path / "결과"
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(out_dir)})
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-speech]")
            wait_for(lambda: exists("[data-testid=nav-tool-transcribe]"))
            click("[data-testid=nav-tool-transcribe]")
            api._events.emit("drop", {"paths": [str(src)]})
            wait_for(lambda: exists("#opt-speakers"), 10)
            js("""(() => { const s = document.querySelector('#opt-speakers');
              Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, 'auto');
              s.dispatchEvent(new Event('change', { bubbles: true })); })()""")
            wait_for(lambda: not exists("[data-testid=engine-gate]"), 20)
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=speaker-names]"), 300)
            report["names"] = js("[...document.querySelectorAll('.speaker-old')].map(e => e.textContent)")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/사람 이름"] = json.loads(js(AUDIT_JS))
            js("""(() => { const i = document.querySelector('[data-testid=speaker-input]');
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(i, '홍길동');
              i.dispatchEvent(new Event('input', { bubbles: true })); })()""")
            click("[data-testid=speaker-rename]")
            wait_for(lambda: js("[...document.querySelectorAll('.speaker-old')].map(e => e.textContent).includes('홍길동')"), 10)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["names"] == ["사람1", "사람2"]
    [out] = list(out_dir.glob("*_받아쓰기.txt"))
    text = Path(out).read_text(encoding="utf-8-sig")
    assert text.startswith("[00:00] 홍길동: 안녕하세요") and "사람2: " in text
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
