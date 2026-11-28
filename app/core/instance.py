"""하나만 실행: 탐색기 오른쪽 클릭 메뉴로 파일을 열 때, 이미 켜진 앱이 있으면 그 창으로 넘긴다.

- 먼저 뜬 앱(주인)은 이름 있는 뮤텍스를 잡고 127.0.0.1의 아무 포트에서 기다린다. 포트와 비밀값은
  %APPDATA%\\MiniHeaven\\instance.json 에 적는다(내 PC 안, 이 사용자만 읽음).
- 나중에 뜬 앱은 그 주소로 파일 경로를 보내고 바로 끝난다.
- 여러 파일을 고르면 윈도우가 파일마다 따로 실행하므로, 주인은 잠깐(0.5초) 모아서 한 번에 넘긴다.
"""

from __future__ import annotations

import ctypes
import json
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Callable

from . import paths

MUTEX_NAME = "Local\\MiniHeavenSingleInstance"
GATHER_SECONDS = 0.5
ERROR_ALREADY_EXISTS = 183


def _file() -> Path:
    return paths.data_dir() / "instance.json"


def acquire() -> object | None:
    """주인이 되면 뮤텍스 핸들(앱이 끝날 때까지 쥐고 있을 것), 이미 주인이 있으면 None."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return None
    return handle


class Server:
    def __init__(self, on_paths: Callable[[list[str]], None]) -> None:
        self.on_paths = on_paths
        self.token = secrets.token_hex(16)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(16)
        self.port = self._sock.getsockname()[1]
        self._pending: list[str] = []
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        _file().write_text(json.dumps({"port": self.port, "token": self.token}), encoding="utf-8")
        threading.Thread(target=self._accept, daemon=True, name="instance").start()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(3)
                data = b""
                try:
                    while chunk := conn.recv(65536):
                        data += chunk
                        if len(data) > 1_000_000:
                            break
                    msg = json.loads(data.decode("utf-8"))
                except (OSError, ValueError):
                    continue
                if not secrets.compare_digest(str(msg.get("token", "")), self.token):
                    continue
                self._add([str(p) for p in msg.get("paths", []) if isinstance(p, str)])

    def _add(self, items: list[str]) -> None:
        with self._lock:
            self._pending.extend(p for p in items if p not in self._pending)
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(GATHER_SECONDS, self._flush)
            self._timer.daemon = True
            self._timer.start()

    def _flush(self) -> None:
        with self._lock:
            items, self._pending = self._pending, []
        self.on_paths(items)

    def close(self) -> None:
        self._sock.close()
        try:
            if json.loads(_file().read_text(encoding="utf-8")).get("port") == self.port:
                _file().unlink()
        except (OSError, ValueError):
            pass


def send(items: list[str], wait: float = 8.0) -> bool:
    """켜져 있는 앱에 경로를 넘긴다. 주인이 막 뜨는 중이면 주소가 생길 때까지 잠깐 기다린다."""
    deadline = time.time() + wait
    while time.time() < deadline:
        try:
            info = json.loads(_file().read_text(encoding="utf-8"))
            with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=2) as s:
                s.sendall(json.dumps({"token": info["token"], "paths": items}, ensure_ascii=False).encode("utf-8"))
            return True
        except (OSError, ValueError, KeyError):
            time.sleep(0.2)
    return False
