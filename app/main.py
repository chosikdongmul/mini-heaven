"""미니프로그램천국 실행: python -m app.main [--dev] [--debug]"""

from __future__ import annotations

import argparse
import sys

import webview
from webview.dom import DOMEventHandler

from .api import Api, system_prefers_dark
from .core import paths

DEV_URL = "http://localhost:5173"


def create_window(api: Api, url: str | None = None, *, hidden: bool = False):
    if url is None:
        index = paths.UI_DIST / "index.html"
        if not index.is_file():
            sys.exit("화면이 빌드되지 않았습니다. ui 폴더에서 `npm install && npm run build`를 먼저 실행하세요.")
        url = str(index)
    window = webview.create_window(
        paths.APP_NAME,
        url,
        js_api=api,
        width=1200,
        height=800,
        min_size=(940, 640),
        # 화면이 뜨기 전 하얗게 번쩍이지 않게
        background_color="#15171D" if system_prefers_dark() else "#F6F7FB",
        hidden=hidden,
    )
    api._attach(window)

    def on_drop(event) -> None:
        dropped = [
            f.get("pywebviewFullPath")
            for f in event.get("dataTransfer", {}).get("files", [])
            if f.get("pywebviewFullPath")
        ]
        if dropped:
            api._events.emit("drop", {"paths": dropped})

    def on_loaded() -> None:
        # 끌어다 놓은 파일의 실제 경로는 파이썬 쪽 drop 처리기에서만 알 수 있다
        window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True)
        window.dom.document.events.dragover += DOMEventHandler(lambda e: None, prevent_default=True)

    window.events.loaded += on_loaded
    return window


def bring_to_front(window) -> None:
    try:
        window.restore()
        window.show()
        window.on_top = True  # 잠깐 맨 위로 올렸다가 되돌린다(다른 창 뒤에 숨지 않게)
        window.on_top = False
    except Exception:
        pass


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--uninstall-helper"]:  # 프로그램 강제 제거: 관리자 권한으로 뜬 쪽(창 없이)
        from .core import uninstall

        sys.exit(uninstall.helper_main(argv[1:]))
    if argv[:1] == ["--selftest"]:  # 설치본 자체 점검(창 없이)
        from .selftest import main as selftest

        sys.exit(selftest(argv[1:]))
    parser = argparse.ArgumentParser(prog="mini-heaven")
    parser.add_argument("--dev", action="store_true", help="Vite 개발 서버(npm run dev) 화면을 띄움")
    parser.add_argument("--debug", action="store_true", help="개발자 도구 열기")
    parser.add_argument("--open", nargs="*", default=[], help="이 파일들로 할 수 있는 도구를 보여 줌(탐색기 오른쪽 클릭 메뉴)")
    args = parser.parse_args(argv)

    from .core import instance

    owner = instance.acquire()
    if owner is None:
        # 이미 켜져 있으면 그 창으로 넘기고 끝낸다
        if instance.send(args.open):
            return
        owner = instance.acquire()  # 주인이 막 꺼졌으면 내가 주인이 된다

    api = Api()
    api._pending_open = list(args.open)
    window = create_window(api, DEV_URL if args.dev else None)

    def opened(items: list[str]) -> None:
        bring_to_front(window)
        if items:
            api._events.emit("drop", {"paths": items})

    server = instance.Server(opened)
    try:
        webview.start(debug=args.debug, private_mode=True)
    finally:
        server.close()
        del owner


if __name__ == "__main__":
    main()
