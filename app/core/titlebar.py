"""창 맨 위 제목 줄을 앱 테마 색으로 칠한다(윈도우 11 DWM).

창 틀은 윈도우 기본 틀 그대로 둔다. 그래야 끌어서 옮기기, 두 번 눌러 최대화, 스냅(최대화 단추에
마우스를 올리면 나오는 배치 고르기), 가장자리 크기 조절, 닫기 단추의 빨간 배경을 윈도우가 그대로 해 준다.
여기서는 제목 줄 바탕·글자·테두리 색과 단추 모양(라이트/다크)만 테마에 맞춘다.
윈도우 10 에서는 색 지정이 안 되고 다크 모드 단추만 바뀐다(실패해도 앱은 그대로).
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
from ctypes import wintypes

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def colorref(hex_color: str) -> int:
    """'#RRGGBB' → COLORREF(0x00BBGGRR)."""
    if not _HEX.match(hex_color):
        raise ValueError(hex_color)
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return r | (g << 8) | (b << 16)


def own_windows(title: str) -> list[int]:
    """이 프로세스의 보이는 최상위 창 중 제목이 title 인 것(앱 본 창)."""
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    pid = os.getpid()
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == title:
                found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found


def _set(hwnd: int, attribute: int, value: int) -> bool:
    v = ctypes.c_int(value)
    hr = ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attribute, ctypes.byref(v), ctypes.sizeof(v))
    return hr == 0


def apply(hwnd: int, *, caption: str, text: str, border: str, dark: bool) -> bool:
    """색을 칠하고, 색 지정까지 됐으면(윈도우 11) True."""
    if sys.platform != "win32":
        return False
    _set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if dark else 0)
    ok = _set(hwnd, DWMWA_CAPTION_COLOR, colorref(caption))
    _set(hwnd, DWMWA_TEXT_COLOR, colorref(text))
    _set(hwnd, DWMWA_BORDER_COLOR, colorref(border))
    return ok

