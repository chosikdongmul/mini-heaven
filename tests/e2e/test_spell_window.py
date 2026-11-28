"""맞춤법 교정을 실제 앱 창에서: 글 넣기 → 검사하기 → 고친 곳 표시 → 하나 되돌리기 → 저장, 라이트·다크 대비."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from app.core import engines, paths
from test_window import AUDIT_JS, wait_for

pytestmark = pytest.mark.e2e

TYPE_JS = """
((v) => {
  const el = document.querySelector('[data-testid=spell-text]');
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, v);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
})(%s)
"""


def test_spell_check_in_real_window(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    if engines.find("model_spellfix") is None:
        pytest.skip("맞춤법 모델 없음")
    import webview

    from app.api import Api
    from app.main import create_window

    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path)})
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
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-spell_check]"))
            click("[data-testid=nav-tool-spell_check]")
            wait_for(lambda: exists("[data-testid=spell-text]"))
            js(TYPE_JS % json.dumps("오늘 저녁에 같이 먹을수 있어?\n그거 내가 할께요 집에왔다"))
            click("[data-testid=spell-check]")
            wait_for(lambda: exists("[data-testid=spell-result]"), 60)
            report["count"] = js("document.querySelector('[data-testid=spell-count]').innerText")
            report["fixed"] = js("document.querySelector('[data-testid=spell-doc]').innerText")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/맞춤법"] = json.loads(js(AUDIT_JS))
            # '할께요' → '할게요' 고침을 되돌리고 저장
            js("[...document.querySelectorAll('[data-testid=spell-mark]')].find(b => b.textContent === '할게요').click()")
            time.sleep(0.2)
            report["after_toggle"] = js("document.querySelector('[data-testid=spell-doc]').innerText")
            click("[data-testid=spell-save]")
            wait_for(lambda: any(tmp_path.glob("맞춤법 교정 - *.txt")), 10)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["fixed"] == "오늘 저녁에 같이 먹을 수 있어?\n그거 내가 할게요 집에 왔다"
    assert "3" in report["count"]
    assert report["after_toggle"] == "오늘 저녁에 같이 먹을 수 있어?\n그거 내가 할께요 집에 왔다"
    [saved] = tmp_path.glob("맞춤법 교정 - *.txt")
    assert Path(saved).read_text(encoding="utf-8") == report["after_toggle"]
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
