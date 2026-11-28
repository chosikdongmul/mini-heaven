"""캐릭터를 실제 앱 창에서: 상태별 움직임·눈 깜빡임, 눌러서 쓰다듬기(클리커) 반응과 횟수 저장,
'움직임' 끄기·캐릭터 숨기기, 말풍선 글자 대비(라이트·다크)."""

from __future__ import annotations

import json
import time

import pytest

from app.core import paths
from test_window import AUDIT_JS, wait_for

pytestmark = pytest.mark.e2e

PET = "[data-testid=pet-hello]"


def test_character_pet_in_real_window():
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.main import create_window

    api = Api()
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def poke(times=1):
        # 사람이 빨리 연달아 누르는 것처럼(연속 누르기 간격 1.2초 안)
        for _ in range(times):
            assert js(f"(() => {{ const b = document.querySelector({json.dumps(PET)}); if (!b) return false; b.click(); return true; }})()")
            time.sleep(0.06)

    def bubble():
        return js("document.querySelector('[data-testid=pet-bubble]')?.textContent ?? null")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            wait_for(lambda: exists(f"{PET} .character-hello"))
            js("Math.random = () => 0.5")  # 가끔 나오는 특별한 말이 시험을 흔들지 않게
            report["reduced"] = js("matchMedia('(prefers-reduced-motion: reduce)').matches")
            report["button"] = js(
                f"(() => {{ const b = document.querySelector({json.dumps(PET)}); return [b.tagName, b.type, b.getAttribute('aria-label'), b.tabIndex]; }})()"
            )
            report["hello_animation"] = js("getComputedStyle(document.querySelector('.character-hello')).animationName")
            report["blink_overlay"] = exists(".character-hello .character-blink") and exists(".character-face .character-blink")
            # 깜빡임: 몇 초 안에 한 번은 눈 감은 그림으로 바뀐다
            report["blinked"] = bool(report["reduced"]) or bool(wait_for(lambda: exists(".character.blinking"), 12, 0.03))

            # 한 번: 말랑 + 웃는 얼굴, 말풍선은 없음
            poke()
            report["face_after_poke"] = exists(f"{PET} .pet-body .character-done")
            report["bubble_1"] = bubble()
            report["bursts_1"] = js("document.querySelectorAll('.pet-burst').length")
            time.sleep(1.5)  # 연속 끊기
            # 세 번 연달아: 웃음 말풍선(화면 낭독기에는 숨김)
            poke(3)
            report["bubble_3"] = bubble()
            report["bubble_hidden_from_reader"] = js("document.querySelector('[data-testid=pet-bubble]')?.getAttribute('aria-hidden')")
            # 다 합쳐 10번째: 고마워요 말풍선
            poke(6)
            report["bubble_10"] = bubble()
            report["pets_attr"] = js(f"document.querySelector({json.dumps(PET)}).dataset.pets")
            wait_for(lambda: api._settings.get("pet_count") == 10, 5)
            report["saved"] = api._settings.get("pet_count")
            # 연달아 6번 넘게 → 간지럼, 10번 넘게 → 어지러움
            time.sleep(1.5)
            poke(7)
            report["bubble_tickle"] = bubble()
            poke(4)
            report["bubble_dizzy"] = bubble()
            report["face_dizzy"] = exists(f"{PET} .pet-body .character-fail")

            # 말풍선 글자 대비(라이트·다크)
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(1.6)
                poke(3)
                time.sleep(0.3)
                assert bubble(), "대비 검사 때 말풍선이 보여야 함"
                report["contrast"][mode] = json.loads(js(AUDIT_JS))

            # 움직임 끄기: 깜빡임 그림·하트 없음, 누르면 반응(말풍선)은 그대로
            time.sleep(1.6)
            api.set_settings({"motion": False})
            wait_for(lambda: js("document.documentElement.dataset.motion") == "off")
            time.sleep(0.2)
            report["blink_when_still"] = js("document.querySelectorAll('.character-blink').length")
            report["animation_when_still"] = js("getComputedStyle(document.querySelector('.character-hello')).animationName")
            poke(3)
            report["bursts_when_still"] = js("document.querySelectorAll('.pet-burst').length")
            report["bubble_when_still"] = bubble()  # 다 합쳐 30번째
            wait_for(lambda: api._settings.get("pet_count") == 30, 5)

            # 캐릭터 숨기기: 쓰다듬기 단추도 없어짐(로고만 남음)
            api.set_settings({"character": False})
            wait_for(lambda: not exists(PET))
            report["characters_when_hidden"] = js("document.querySelectorAll('main .character, main .character-pet').length")
            # 숨겨도 저장한 횟수는 남는다(창을 닫았다 켜도)
            report["saved_end"] = api._settings.get("pet_count")
        except Exception as exc:  # 창을 닫아야 테스트가 끝나므로 잡아서 보고
            report["error"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)

    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "error" not in report, report
    assert report["button"] == ["BUTTON", "button", "마스코트 쓰다듬기", 0]
    if not report["reduced"]:
        assert report["hello_animation"] == "mh-sway"
        assert report["blink_overlay"] is True
        assert report["bursts_1"] >= 1
    assert report["blinked"] is True
    assert report["face_after_poke"] is True
    assert report["bubble_1"] is None
    assert report["bubble_3"] == "좋아요!"
    assert report["bubble_hidden_from_reader"] == "true"
    assert report["bubble_10"] == "10번째 쓰다듬! 고마워요"
    assert report["pets_attr"] == "10" and report["saved"] == 10
    assert report["bubble_tickle"] == "간지러워요!"
    assert report["bubble_dizzy"] == "어지러워요…" and report["face_dizzy"] is True
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
    assert report["blink_when_still"] == 0
    assert report["animation_when_still"] == "none"
    assert report["bursts_when_still"] == 0
    assert report["bubble_when_still"] == "30번째 쓰다듬! 고마워요"
    assert report["characters_when_hidden"] == 0
    assert report["saved_end"] == 30
