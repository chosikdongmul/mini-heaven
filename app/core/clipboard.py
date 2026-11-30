"""윈도우 클립보드 읽기: 글자(다운로드 화면의 '복사해 둔 링크 받을까요?'), 그림·파일 목록(Ctrl+V 로 넣기).

그림은 %APPDATA%\\MiniHeaven\\clipboard 에 PNG 로 저장해 보통 파일처럼 도구에 넣는다(7일 지나면 지움).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

CF_UNICODETEXT = 13


def read_text() -> str | None:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except OSError:
        return None
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    if not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


# ---------- 그림·파일 목록 ----------

CF_BITMAP, CF_DIB, CF_HDROP, CF_DIBV5 = 2, 8, 15, 17
KEEP_DAYS = 7


def _available(fmt: int) -> bool:
    try:
        return bool(ctypes.windll.user32.IsClipboardFormatAvailable(fmt))
    except OSError:
        return False


def _png_format() -> int:
    try:
        return int(ctypes.windll.user32.RegisterClipboardFormatW("PNG"))
    except OSError:
        return 0


def status() -> dict:
    """지금 클립보드에 그림·파일이 있는지(가볍게, 내용은 읽지 않음)"""
    png = _png_format()
    return {"image": any(_available(f) for f in (CF_BITMAP, CF_DIB, CF_DIBV5)) or bool(png and _available(png)),
            "files": _available(CF_HDROP)}


def folder():
    import time

    from . import paths

    d = paths.data_dir() / "clipboard"
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.png"):
        try:
            if time.time() - old.stat().st_mtime > KEEP_DAYS * 86400:
                old.unlink()
        except OSError:
            pass
    return d


def grab():
    """클립보드 내용: PIL 그림, 파일 경로 목록, 또는 None"""
    try:
        from PIL import ImageGrab

        return ImageGrab.grabclipboard()
    except Exception:  # 다른 프로그램이 클립보드를 잡고 있는 등
        return None


def save_image(img):
    """그림을 '클립보드 그림 <날짜 시각>.png' 로 저장하고 경로를 돌려준다."""
    import time

    from . import files

    if img.mode not in ("RGB", "RGBA", "L", "LA"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
    path = files.unique_path(folder() / f"클립보드 그림 {time.strftime('%Y-%m-%d %H-%M-%S')}.png")
    img.save(path, "PNG")
    return path


def inputs() -> list[str]:
    """Ctrl+V 로 넣을 파일들: 탐색기에서 복사한 파일이면 그 파일들, 그림이면 저장한 PNG 하나"""
    from pathlib import Path

    from PIL import Image

    got = grab()
    if isinstance(got, list):
        return [str(p) for p in got if Path(p).exists()]
    if isinstance(got, Image.Image):
        return [str(save_image(got))]
    return []
