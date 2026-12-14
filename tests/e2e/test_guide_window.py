"""사용 설명서 화면을 실제 앱 창에서: 왼쪽 메뉴·홈에서 열기, 그림 읽기·크게 보기, '도구 열기' 단추,
대표 색 테마(밝기마다 기본 + 대비 여유가 가장 적은 테마) 글자 대비, 가장 작은 창(940×640) × 글꼴 전부에서 넘침 없음,
고칠 곳 안내. 모든 색 테마 조합의 색 짝은 tests/test_theme_contrast.py 가 창 없이 잰다."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from app.core import guide, paths
from test_theme_contrast import hardest_combos
from test_window import AUDIT_JS, OVERFLOW_JS, wait_for

pytestmark = pytest.mark.e2e


def test_guide_in_real_window(tmp_path, monkeypatch):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음: ui 폴더에서 npm run build")
    import webview

    from app.api import Api
    from app.main import create_window

    # 고칠 곳 안내를 보려고 일부러 틀린 설명서도 하나(그림 폴더는 실제 것을 복사)
    broken = tmp_path / "guide"
    shutil.copytree(guide.guide_dir() / "img", broken / "img")
    (broken / "guide.md").write_text("# 시험\n## 묶음\n### 칸\n그림: 없는그림.webp\n도구: 없는 도구\n", encoding="utf-8")

    api = Api()
    api.set_settings({"theme": "light"})
    real = guide.load(api.bootstrap()["tools"])
    window = create_window(api)
    report: dict = {"contrast": {}, "overflow": {}}
    themes = api.bootstrap()["themes"]
    hardest = hardest_combos()
    looks = [(mode, pid, accent) for mode in ("light", "dark") for pid, accent in (("default", "theme"), hardest[mode])]
    fonts = [f["id"] for f in themes["fonts"]]

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return false; e.click(); return true; }})()"), selector

    def open_guide():
        click("[data-testid=nav-home]")
        wait_for(lambda: exists(".home"))
        click("[data-testid=nav-guide]")
        wait_for(lambda: exists("[data-testid=guide-section]"), 10)

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            # 홈의 안내 글로 열기
            click("[data-testid=home-guide]")
            wait_for(lambda: exists("[data-testid=guide-section]"), 10)
            report["sections"] = js("document.querySelectorAll('[data-testid=guide-section]').length")
            report["items"] = js("document.querySelectorAll('[data-testid=guide-item]').length")
            report["toc"] = js("document.querySelectorAll('[data-testid=guide-toc] button').length")
            report["title"] = js("document.querySelector('.guide-head h1').textContent")
            report["problems_box"] = exists("[data-testid=guide-problems]")
            report["doc_button"] = exists("[data-testid=guide-document]")
            # 첫 그림은 바로, 마지막 그림은 내려가면 읽힌다
            wait_for(lambda: exists("[data-testid=guide-shot] img"), 10)
            js("[...document.querySelectorAll('[data-testid=guide-shot]')].pop().scrollIntoView()")
            wait_for(lambda: js("[...document.querySelectorAll('[data-testid=guide-shot]')].pop().querySelector('img')?.naturalWidth > 0"), 10)
            report["last_image_width"] = js("[...document.querySelectorAll('[data-testid=guide-shot] img')].pop().naturalWidth")
            # 크게 보기 → Esc 로 닫기
            click("[data-testid=guide-shot]")
            wait_for(lambda: exists("[data-testid=guide-zoom] img"))
            js("window.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
            wait_for(lambda: not exists("[data-testid=guide-zoom]"))
            report["zoom"] = True
            # 이 도구 열기
            click("[data-testid=guide-open-media_trim]")
            wait_for(lambda: exists("[data-testid=tool-media_trim]"), 10)
            report["open_tool"] = True

            # 대표 색 테마 × 라이트·다크 글자 대비(설명서 화면 전체)
            for mode, pid, accent in looks:
                api.set_settings({"theme": mode, "accent": accent, "palette": pid})
                open_guide()
                wait_for(lambda: js("document.documentElement.dataset.palette") == pid and js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.35)
                report["contrast"][f"{mode}/{pid}/{accent}"] = json.loads(js(AUDIT_JS))
            api.set_settings({"theme": "light", "palette": "default", "accent": "theme"})

            # 가장 작은 창 × 글꼴 전부: 넘침 없음
            window.resize(940, 640)
            time.sleep(0.5)
            for font in fonts:
                api.set_settings({"font": font})
                open_guide()
                time.sleep(0.5)
                result = json.loads(js(OVERFLOW_JS))
                if any(result.values()):
                    report["overflow"][font] = result
            api.set_settings({"font": fonts[0]})

            # 틀린 설명서: 맨 위에 고칠 곳을 알려 준다(라이트·다크 대비도)
            monkeypatch.setattr(guide, "guide_dir", lambda: broken)
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                open_guide()
                wait_for(lambda: exists("[data-testid=guide-problems] li"), 10)
                time.sleep(0.35)
                report["contrast"][f"{mode}/고칠 곳"] = json.loads(js(AUDIT_JS))
            report["problems_text"] = js("document.querySelector('[data-testid=guide-problems]').innerText")
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=1))
    assert "exception" not in report, report
    assert report["sections"] == len(real["sections"]) and report["toc"] == len(real["sections"])
    assert report["items"] == sum(len(s["items"]) for s in real["sections"])
    assert report["title"] == real["title"] and not report["problems_box"] and report["doc_button"]
    assert report["last_image_width"] >= 1000 and report["zoom"] and report["open_tool"]
    assert "없는그림.webp" in report["problems_text"] and "없는 도구" in report["problems_text"]
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
    assert len(report["contrast"]) == len(looks) + 2
    assert not report["overflow"], report["overflow"]
