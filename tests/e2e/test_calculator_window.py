"""계산기를 실제 앱 창에서: 단추로 계산·결과에 이어 계산·기록, 공학 함수, 퍼센트 카드 4가지, 라이트·다크 대비."""

from __future__ import annotations

import json
import time

import pytest

from app.core import paths
from test_window import AUDIT_JS, wait_for

pytestmark = pytest.mark.e2e

PRESS_JS = """
((labels) => {
  for (const k of labels) {
    const b = [...document.querySelectorAll('.calc-key')].find((x) => x.textContent === k);
    if (!b) return 'missing ' + k;
    b.click();
  }
  return 'ok';
})(%s)
"""

SET_JS = """
((id, v) => {
  const el = document.querySelector(`[data-testid=pct-${id}]`);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
})(%s, %s)
"""


def test_calculator_in_real_window():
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

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def press(*labels):
        assert js(PRESS_JS % json.dumps(list(labels))) == "ok", labels
        time.sleep(0.15)

    def text(selector):
        return js(f"document.querySelector({json.dumps(selector)})?.textContent ?? ''")

    def audit(label):
        for mode in ("light", "dark"):
            api.set_settings({"theme": mode})
            wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
            time.sleep(0.4)
            report["contrast"][f"{mode}/{label}"] = json.loads(js(AUDIT_JS))

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-calculator]"))
            click("[data-testid=nav-tool-calculator]")
            wait_for(lambda: exists("[data-testid=calc-expr]"))
            press("1", "2", "+", "3", "×", "4")
            report["preview"] = text("[data-testid=calc-preview]")
            press("=")
            report["after_equals"] = js("document.querySelector('[data-testid=calc-expr]').value")
            press("×", "2", "=")
            report["continued"] = js("document.querySelector('[data-testid=calc-expr]').value")
            press("÷", "0")
            report["divzero"] = text("[data-testid=calc-preview]")
            report["history"] = js("document.querySelectorAll('[data-testid=calc-history] li').length")
            audit("일반")

            click("[data-testid=calc-mode-sci]")
            wait_for(lambda: exists("[data-testid=calc-angle]"))
            click("[data-testid=calc-clear]")
            press("sin", "3", "0", ")", "+", "5", "n!")
            report["sci"] = text("[data-testid=calc-preview]")
            audit("공학")

            click("[data-testid=calc-mode-percent]")
            wait_for(lambda: exists("[data-testid=pct-of-a]"))
            for pid, v in (("of-a", "50,000"), ("of-b", "15"), ("what-a", "200"), ("what-b", "50"),
                           ("chg-a", "100"), ("chg-b", "125"), ("app-a", "10000"), ("app-b", "30")):
                js(SET_JS % (json.dumps(pid), json.dumps(v)))
            click("[data-testid=pct-app-down]")
            time.sleep(0.3)
            report["pct"] = [text(f"[data-testid=pct-{k}-answer]") for k in ("of", "what", "change", "apply")]
            audit("퍼센트")
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["preview"] == "= 24"
    assert report["after_equals"] == "24" and report["continued"] == "48"
    assert report["divzero"] == "0으로 나눌 수 없어요"
    assert report["history"] == 2
    assert report["sci"] == "= 120.5"
    assert report["pct"] == ["7,500", "25%", "25% 증가", "7,000"]
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
