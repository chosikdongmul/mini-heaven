"""녹화하는 영역 둘레에 보이는 테두리(꿀캠처럼). 영역 바로 바깥에 얇은 창 4개를 띄운다.

- 영역 바깥에 그리므로 녹화 영상에는 안 찍히고, 혹시 몰라 '캡처에서 빼기'도 건다.
- 마우스는 그대로 통과한다(WS_EX_TRANSPARENT), 포커스도 가져가지 않는다.
- 좌표는 실제 화면 픽셀(box). 화면 배율을 모르는(DPI 비인식) 프로그램이면 논리 픽셀로 바꿔 놓는다.
- Win32 를 ctypes 로 직접 부른다(창 클래스 이름은 한 번만 등록하고 함께 씀).
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

WDA_EXCLUDEFROMCAPTURE = 0x11
CLASS_NAME = "MiniHeavenRecFrame"
THICK = 3

WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT = 0x8, 0x80, 0x20
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
SW_SHOWNOACTIVATE, LWA_ALPHA, WM_QUIT = 4, 0x2, 0x12

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]


user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = wintypes.HWND
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetClassLongPtrW.restype = ctypes.c_size_t
gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

_proc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))  # 지우지 않게 모듈에 붙잡아 둔다
_class_lock = threading.Lock()
_class_ready = False


def _register() -> None:
    global _class_ready
    with _class_lock:
        if _class_ready:
            return
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = _proc
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.lpszClassName = CLASS_NAME
        if not user32.RegisterClassExW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:  # 1410: 이미 등록됨
            raise ctypes.WinError(ctypes.get_last_error())
        _class_ready = True


def _scale() -> float:
    """실제 픽셀 → 이 프로그램이 쓰는 좌표 배율"""
    from . import recorder

    try:
        physical = recorder.primary_size()[0]
        logical = ctypes.windll.user32.GetSystemMetrics(0)
        return logical / physical if physical else 1.0
    except Exception:
        return 1.0


def _colorref(hex_color: str) -> int:
    v = int(hex_color.lstrip("#")[:6], 16)
    r, g, b = (v >> 16) & 255, (v >> 8) & 255, v & 255
    return r | (g << 8) | (b << 16)


class Frame:
    """show() 로 띄우고 close() 로 닫는다."""

    def __init__(self, box: tuple[int, int, int, int], color: str) -> None:
        self.box = box
        self.color = color
        self.hwnds: list[int] = []
        self.error = ""
        self._thread_id = 0
        self._brush = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="rec-frame")

    def show(self) -> "Frame":
        self._thread.start()
        self._ready.wait(3)
        return self

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        try:
            _register()
            self._brush = gdi32.CreateSolidBrush(_colorref(self.color))
            hinst = kernel32.GetModuleHandleW(None)
            s = _scale()
            x, y, w, h = self.box
            x0, y0 = round((x - THICK) * s), round((y - THICK) * s)
            x1, y1 = round((x + w + THICK) * s), round((y + h + THICK) * s)
            t = max(2, round(THICK * s))
            rects = [(x0, y0, x1 - x0, t), (x0, y1 - t, x1 - x0, t), (x0, y0, t, y1 - y0), (x1 - t, y0, t, y1 - y0)]
            ex = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_LAYERED
            for rx, ry, rw, rh in rects:
                hwnd = user32.CreateWindowExW(ex, CLASS_NAME, "", WS_POPUP, rx, ry, rw, rh, None, None, hinst, None)
                if not hwnd:
                    raise ctypes.WinError(ctypes.get_last_error())
                # 창마다 배경을 칠하지 않고, 클래스 배경 대신 이 창의 배경 붓을 바꾼다
                user32.SetClassLongPtrW(hwnd, -10, self._brush or 0)  # GCLP_HBRBACKGROUND
                user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)
                user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
                user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                self.hwnds.append(hwnd)
        except Exception as exc:  # 테두리는 덤: 못 띄워도 녹화는 계속
            self.error = repr(exc)
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        for hwnd in self.hwnds:
            user32.DestroyWindow(hwnd)
        self.hwnds = []

    def close(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(3)
        if self._brush:
            gdi32.DeleteObject(self._brush)
            self._brush = None


def show(box: tuple[int, int, int, int]) -> Frame | None:
    """테두리 색은 지금 강조색(어두운 테마 값: 화면 위에서 잘 보임)."""
    try:
        from . import assets
        from .settings import Settings

        themes = assets.themes()
        try:
            accent_id = Settings().get("accent")
        except Exception:
            accent_id = "sky"
        color = (themes["accents"].get(accent_id) or next(iter(themes["accents"].values())))["dark"]["accent"]
        return Frame(box, color).show()
    except Exception:
        return None
