"""백엔드 → 화면 알림. 창이 없을 때(테스트)는 구독자에게만 보낸다."""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

Listener = Callable[[str, Any], None]


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: list[Listener] = []
        self._window = None

    def attach_window(self, window) -> None:
        self._window = window

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def emit(self, kind: str, payload: Any) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            listener(kind, payload)
        window = self._window
        if window is not None:
            detail = json.dumps({"kind": kind, "payload": payload}, ensure_ascii=False)
            try:
                window.evaluate_js(
                    f"window.dispatchEvent(new CustomEvent('mh', {{detail: {detail}}}))"
                )
            except Exception:
                # 창이 닫히는 중이면 그냥 버린다
                pass
