"""하나만 실행: 나중에 뜬 앱은 켜진 앱으로 파일을 넘기고 바로 끝나며, 여러 파일은 한 번에 모인다."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app.core import instance

ROOT = Path(__file__).resolve().parents[1]


def test_server_gathers_paths():
    got: list[list[str]] = []
    done = threading.Event()
    server = instance.Server(lambda items: (got.append(items), done.set()))
    try:
        assert instance.send(["C:/가/사진1.jpg"]) and instance.send(["C:/가/사진2.jpg", "C:/가/사진1.jpg"])
        assert done.wait(3)
        assert got == [["C:/가/사진1.jpg", "C:/가/사진2.jpg"]]  # 0.5초 안에 온 것은 한 번에, 겹치는 것은 한 번만
    finally:
        server.close()


def test_wrong_token_ignored():
    got = []
    server = instance.Server(got.append)
    try:
        import json
        import socket

        with socket.create_connection(("127.0.0.1", server.port)) as s:
            s.sendall(json.dumps({"token": "x", "paths": ["C:/악성"]}).encode())
        time.sleep(1)
        assert got == []
    finally:
        server.close()


def test_second_launch_forwards_and_exits(tmp_path, isolated_home):
    """이 시험 프로세스가 '켜진 앱' 역할: 뮤텍스를 쥐고 기다린다. 두 번째 실행은 창 없이 넘기고 끝나야 한다."""
    owner = instance.acquire()
    if owner is None:
        pytest.skip("실제 미니프로그램천국이 켜져 있어 '하나만 실행' 자리를 시험이 잡을 수 없음")
    got: list[list[str]] = []
    done = threading.Event()
    server = instance.Server(lambda items: (got.append(items), done.set()))
    target = tmp_path / "탐색기에서 고른 파일 📄.pdf"
    target.write_bytes(b"%PDF")
    try:
        env = dict(os.environ, MINIHEAVEN_HOME=str(isolated_home))
        start = time.time()
        proc = subprocess.run([sys.executable, "-m", "app.main", "--open", str(target)], cwd=ROOT, env=env, timeout=60)
        assert proc.returncode == 0 and time.time() - start < 30
        assert done.wait(3) and got == [[str(target)]]
        assert instance.acquire() is None  # 아직 주인이 있음
    finally:
        server.close()
        import ctypes

        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(owner))
