"""만든 사람 표시를 실제 앱 창에서: 홈 아래·설정 '정보'에 마크와 이름, 라이트·다크 대비."""

from __future__ import annotations

import json
import time

import pytest

from app.core import paths
from test_window import AUDIT_JS, wait_for

pytestmark = pytest.mark.e2e


def test_maker_shown_in_real_window(tmp_path):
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

    def drive():
        try:
            wait_for(lambda: exists("[data-testid=home-maker]"), 30)
            report["home"] = js("document.querySelector('[data-testid=home-maker]').innerText")
            report["home_mark"] = js("!!document.querySelector('[data-testid=home-maker] img')")
            js("document.querySelector('[data-testid=nav-settings]').click()")
            wait_for(lambda: exists("[data-testid=about]"), 10)
            js("document.querySelector('[data-testid=about]').scrollIntoView()")
            report["about"] = js("document.querySelector('[data-testid=about]').innerText")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/정보"] = json.loads(js(AUDIT_JS))
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert "chosikdongmul" in report["home"] and report["home_mark"]
    assert "chosikdongmul" in report["about"] and paths.VERSION in report["about"]
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
