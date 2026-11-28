"""미리보기 재생용 작은 파일 서버.

화면(WebView2)의 <video>/<audio>는 파일을 URL로만 열 수 있어서, 사용자가 넣은 파일만 골라
127.0.0.1에서 내보낸다. 바깥에서는 접속할 수 없고, 주소에는 실행할 때마다 바뀌는 비밀값이 들어간다.
등록하지 않은 파일은 열 수 없다. 탐색(seek)을 위해 Range 요청을 지원한다.
"""

from __future__ import annotations

import mimetypes
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Chromium은 MOV(H.264)를 video/mp4로 주면 재생한다
_TYPES = {".mov": "video/mp4", ".m4v": "video/mp4", ".m4a": "audio/mp4", ".mkv": "video/webm", ".wav": "audio/wav"}


class MediaServer:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(16)
        self._files: dict[str, Path] = {}
        self._ids: dict[Path, str] = {}
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None

    def start(self) -> None:
        if self._httpd:
            return
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:  # 콘솔을 어지럽히지 않게
                pass

            def do_GET(self) -> None:  # noqa: N802
                server._serve(self)

            def do_HEAD(self) -> None:  # noqa: N802
                server._serve(self, head=True)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True
        threading.Thread(target=self._httpd.serve_forever, daemon=True, name="mediaserver").start()

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd = None

    def url(self, path: str) -> str:
        self.start()
        p = Path(path).resolve()
        with self._lock:
            fid = self._ids.get(p)
            if fid is None:
                fid = secrets.token_urlsafe(8)
                self._ids[p] = fid
                self._files[fid] = p
        assert self._httpd is not None
        return f"http://127.0.0.1:{self._httpd.server_address[1]}/{self.token}/{fid}{p.suffix.lower()}"

    def _serve(self, h: BaseHTTPRequestHandler, head: bool = False) -> None:
        parts = h.path.split("?")[0].strip("/").split("/")
        fid = Path(parts[1]).stem if len(parts) == 2 else ""
        file = self._files.get(fid) if len(parts) == 2 and secrets.compare_digest(parts[0], self.token) else None
        if file is None or not file.is_file():
            h.send_error(404)
            return
        size = file.stat().st_size
        start, end = 0, size - 1
        rng = h.headers.get("Range")
        status = 200
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            try:
                if a:
                    start = int(a)
                    end = min(int(b), size - 1) if b else size - 1
                else:
                    start = max(0, size - int(b))
                status = 206
            except ValueError:
                pass
            if start > end or start >= size:
                h.send_response(416)
                h.send_header("Content-Range", f"bytes */{size}")
                h.end_headers()
                return
        ctype = _TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        h.send_response(status)
        h.send_header("Content-Type", ctype)
        h.send_header("Accept-Ranges", "bytes")
        h.send_header("Content-Length", str(end - start + 1))
        h.send_header("Access-Control-Allow-Origin", "*")  # 미리 듣기의 WebAudio가 소리를 읽을 수 있게
        h.send_header("Cache-Control", "no-store")
        if status == 206:
            h.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        h.end_headers()
        if head:
            return
        try:
            with open(file, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(1 << 16, left))
                    if not chunk:
                        break
                    h.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionError, OSError):
            pass  # 재생 위치를 옮기면 브라우저가 연결을 끊는다

