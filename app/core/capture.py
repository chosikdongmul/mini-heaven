"""화면 캡처: 전체 화면 / 창 / 영역(화면을 덮는 선택 창), 클립보드 복사, 전역 단축키(Ctrl+Alt+S).

찍은 그림은 %APPDATA%\\MiniHeaven\\capture-history 에 기록으로 남기고(표시는 따로 저장), 캡처 화면에는 미리보기 서버 주소로 보여 준다.
"""

from __future__ import annotations

import base64
import ctypes
import io
import re
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path
from typing import Callable

from PIL import Image

from . import paths

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi


# ---------- 지난 캡처(기록) ----------
# %APPDATA%\MiniHeaven\capture-history\<번호>\ 에 원본(shot.png)·작은 그림(thumb.jpg)·정보(meta.json)·
# 표시(marks.json: 표시 목록 + 다시 하기 목록)를 둔다. 원본 그림은 고치지 않고, 표시는 따로 저장해 다시 열면 고칠 수 있다.
HISTORY_MAX = 200  # 가장 최근 200장까지
HISTORY_DAYS = 90  # 90일 지난 것은 지움
_ID = re.compile(r"\d{8}-\d{9}-[0-9a-f]{6}")
MARKS_MAX_BYTES = 4 * 1024 * 1024


def history_dir() -> Path:
    d = paths.data_dir() / "capture-history"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _item_dir(item_id: str) -> Path | None:
    if not isinstance(item_id, str) or not _ID.fullmatch(item_id):
        return None
    d = history_dir() / item_id
    return d if (d / "shot.png").is_file() else None


def prune() -> int:
    """오래된 것(90일)과 200장 넘는 것을 지운다. 지운 개수"""
    import shutil

    items = sorted((d for d in history_dir().iterdir() if d.is_dir() and _ID.fullmatch(d.name)), key=lambda d: d.name, reverse=True)
    cutoff = time.time() - HISTORY_DAYS * 86400
    gone = 0
    for i, d in enumerate(items):
        if i >= HISTORY_MAX or d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            gone += 1
    return gone


def _save(img: Image.Image) -> Path:
    """찍은 그림을 기록에 넣고 원본 경로를 돌려준다(번호는 폴더 이름)."""
    import json

    now = time.time()
    item_id = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}{int(now * 1000) % 1000:03d}-{uuid.uuid4().hex[:6]}"  # 1/1000초까지: 순서대로
    d = history_dir() / item_id
    d.mkdir()
    img.save(d / "shot.png", "PNG")
    thumb = img.convert("RGB")
    thumb.thumbnail((360, 240))
    thumb.save(d / "thumb.jpg", "JPEG", quality=82)
    (d / "meta.json").write_text(json.dumps({"created": time.time(), "width": img.width, "height": img.height}), encoding="utf-8")
    prune()
    return d / "shot.png"


def item_id_of(shot: str | Path) -> str:
    return Path(shot).parent.name


def _read_json(path: Path, default):
    import json

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def history(page: int = 1, per_page: int = 12) -> dict:
    """지난 캡처 한 쪽(최근 것부터)"""
    items = sorted((d for d in history_dir().iterdir() if d.is_dir() and _ID.fullmatch(d.name) and (d / "shot.png").is_file()),
                   key=lambda d: d.name, reverse=True)
    per_page = max(1, min(60, int(per_page)))
    pages = max(1, -(-len(items) // per_page))
    page = max(1, min(pages, int(page)))
    result = []
    for d in items[(page - 1) * per_page: page * per_page]:
        meta = _read_json(d / "meta.json", {})
        marks = _read_json(d / "marks.json", {})
        result.append({"id": d.name, "thumb": str(d / "thumb.jpg") if (d / "thumb.jpg").is_file() else str(d / "shot.png"),
                       "created": meta.get("created") or d.stat().st_mtime, "width": meta.get("width"), "height": meta.get("height"),
                       "marks": len(marks.get("marks") or [])})
    return {"items": result, "total": len(items), "page": page, "pages": pages, "per_page": per_page,
            "keep": {"max": HISTORY_MAX, "days": HISTORY_DAYS}}


def open_item(item_id: str) -> dict | None:
    d = _item_dir(item_id)
    if d is None:
        return None
    meta = _read_json(d / "meta.json", {})
    marks = _read_json(d / "marks.json", {})
    item = {"id": item_id, "path": str(d / "shot.png"), "width": meta.get("width"), "height": meta.get("height"),
            "marks": marks.get("marks") or [], "redo": marks.get("redo") or []}
    if "past" in marks or "future" in marks:  # 지금 형식: 되돌리기·다시 하기 상태 목록
        item["past"] = marks.get("past") or []
        item["future"] = marks.get("future") or []
    return item


def save_marks(item_id: str, data: dict) -> bool:
    """표시(그린 것 목록)와 되돌리기(past)·다시 하기(future) 상태 목록을 저장. 원본 그림은 그대로.
    예전 형식(redo: 다시 그릴 표시 목록)도 받는다. 너무 크면(긴 펜 선이 많이 쌓임) 오래된 되돌리기부터 줄인다."""
    import json

    d = _item_dir(item_id)
    if d is None or not isinstance(data, dict):
        return False
    lst = lambda k: data.get(k) if isinstance(data.get(k), list) else []  # noqa: E731
    clean = {"marks": lst("marks"), "updated": time.time()}
    if "past" in data or "future" in data:
        clean.update(past=lst("past"), future=lst("future"))
    else:
        clean["redo"] = lst("redo")
    text = json.dumps(clean, ensure_ascii=False)
    while len(text.encode("utf-8")) > MARKS_MAX_BYTES and clean.get("past"):
        clean["past"] = clean["past"][len(clean["past"]) // 2 + 1:]  # 오래된 되돌리기 절반을 버림
        text = json.dumps(clean, ensure_ascii=False)
    if len(text.encode("utf-8")) > MARKS_MAX_BYTES:
        return False
    tmp = d / "marks.json.tmp"
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(d / "marks.json")
    return True


def delete_item(item_id: str) -> bool:
    import shutil

    d = _item_dir(item_id)
    if d is None:
        return False
    shutil.rmtree(d, ignore_errors=True)
    return not d.exists()


def clear_history() -> int:
    import shutil

    n = 0
    for d in history_dir().iterdir():
        if d.is_dir() and _ID.fullmatch(d.name):
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def _mss():
    import mss

    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def _primary(sct) -> dict:
    """주 모니터(mss 가 알려 주면 그것, 아니면 첫 번째)"""
    return next((m for m in sct.monitors[1:] if m.get("is_primary")), sct.monitors[1])


def monitors() -> list[dict]:
    """연결된 모니터들(번호 1부터, 실제 픽셀). 주 모니터 표시"""
    with _mss() as sct:
        prim = _primary(sct)
        return [{"index": i, "left": m["left"], "top": m["top"], "width": m["width"], "height": m["height"],
                 "primary": m is prim or (m["left"], m["top"]) == (prim["left"], prim["top"]), "name": m.get("name") or ""}
                for i, m in enumerate(sct.monitors[1:], 1)]


def grab(region: tuple[int, int, int, int] | None = None, monitor: int | None = None) -> Image.Image:
    """region: (left, top, width, height) 실제 화면 픽셀. 없으면 monitor: 0 = 모든 모니터를 한 장으로,
    1~ = 그 모니터, None = 주 모니터."""
    with _mss() as sct:
        if region:
            box = {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
        elif monitor is not None and 0 <= int(monitor) < len(sct.monitors):
            box = sct.monitors[int(monitor)]
        else:
            box = _primary(sct)
        shot = sct.grab(box)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


# ---------- 창 ----------

def windows(exclude_title: str | None = None) -> list[dict]:
    """찍을 수 있는 창(보이는, 제목 있는, 최소화되지 않은 창). 맨 위 창부터(화면에 겹친 순서대로).
    rect 는 실제 화면 픽셀 (왼쪽, 위, 너비, 높이)."""
    result: list[dict] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or _cloaked(hwnd) or not _alt_tab(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        rect = window_rect(hwnd)
        if title and title != exclude_title and rect and rect[2] > 80 and rect[3] > 60 and title not in ("Program Manager",):
            result.append({"hwnd": int(hwnd), "title": title, "rect": rect})
        return True

    user32.EnumWindows(proc(visit), 0)
    return result


WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11


def own_windows(title: str) -> list[int]:
    """이 프로그램(같은 프로세스)이 띄운, 제목이 title 인 보이는 창들"""
    import os

    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid() and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == title:
                found.append(int(hwnd))
        return True

    user32.EnumWindows(proc(visit), 0)
    return found


def set_excluded(hwnd: int, on: bool) -> bool:
    """창을 그대로 두고 화면 찍기에서만 빼기(윈도우 10 2004 이상). 되면 True"""
    return bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE))


GWL_EXSTYLE, GW_OWNER = -20, 4
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x80, 0x40000, 0x08000000


def _alt_tab(hwnd) -> bool:
    """Alt+Tab 에 나오는 창만(펜 입력판·알림 같은 보조 창은 빼기)"""
    user32.GetWindowLongW.restype = ctypes.c_long
    ex = user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE) & 0xFFFFFFFF
    if ex & WS_EX_APPWINDOW:
        return True
    if ex & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
        return False
    return not user32.GetWindow(wintypes.HWND(hwnd), GW_OWNER)


def _cloaked(hwnd) -> bool:
    """보이는 것처럼 표시되지만 실제로는 감춰진 창(설정 앱 뒤편, 알림 대기 창 등)"""
    value = wintypes.DWORD()
    ok = dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(value), ctypes.sizeof(value)) == 0
    return ok and value.value != 0


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    rect = wintypes.RECT()
    # 그림자를 뺀 실제 창 테두리
    if dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            return None
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def grab_window(hwnd: int) -> Image.Image | None:
    rect = window_rect(hwnd)
    if not rect:
        return None
    user32.SetForegroundWindow(wintypes.HWND(hwnd))
    time.sleep(0.35)
    return grab(rect)


# ---------- 영역 선택(화면을 덮는 창) ----------

OVERLAY_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;overflow:hidden;cursor:crosshair;user-select:none}
#shot{position:fixed;inset:0;width:100%;height:100%;object-fit:fill;pointer-events:none}
#dim{position:fixed;inset:0;background:rgba(0,0,0,.35)}
#sel{position:fixed;border:2px solid __FG__;box-shadow:0 0 0 9999px rgba(0,0,0,.35);display:none;pointer-events:none}
#win{position:fixed;border:3px solid __ACCENT__;box-shadow:0 0 0 9999px rgba(0,0,0,.35);display:none;pointer-events:none;box-sizing:border-box}
#tip{position:fixed;top:24px;left:50%;transform:translateX(-50%);padding:10px 18px;border-radius:10px;
background:__BG__;color:__FG__;font:15px 'Malgun Gothic',sans-serif;pointer-events:none}
</style></head><body>
<img id="shot" src="__SRC__" draggable="false"><div id="dim"></div><div id="sel"></div><div id="win"></div><div id="tip">__TIP__</div>
<script>
const MODE='__MODE__', RECTS=__RECTS__;
const sel=document.getElementById('sel'), dim=document.getElementById('dim'), win=document.getElementById('win');
addEventListener('dragstart',e=>e.preventDefault());
addEventListener('keydown',e=>{if(e.key==='Escape')pywebview.api.cancel()});
if(MODE==='window'){
 // 마우스 아래의 맨 위 창에 테두리를 그리고, 누르면 그 창을 고른다
 let hit=-1;
 const find=(e)=>{const x=e.clientX/innerWidth,y=e.clientY/innerHeight;
  return RECTS.findIndex(r=>x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h)};
 addEventListener('mousemove',e=>{const i=find(e);if(i===hit)return;hit=i;
  if(i<0){win.style.display='none';dim.style.display='block';return}
  const r=RECTS[i];dim.style.display='none';
  Object.assign(win.style,{display:'block',left:r.x*innerWidth+'px',top:r.y*innerHeight+'px',width:r.w*innerWidth+'px',height:r.h*innerHeight+'px'})});
 addEventListener('mousedown',e=>{e.preventDefault();const i=find(e);if(i>=0)pywebview.api.pick(i)});
}else{
 let s=null;
 const box=(e)=>{const x=Math.min(s.x,e.clientX),y=Math.min(s.y,e.clientY);return{x,y,w:Math.abs(e.clientX-s.x),h:Math.abs(e.clientY-s.y)}};
 addEventListener('mousedown',e=>{e.preventDefault();s={x:e.clientX,y:e.clientY};dim.style.display='none';sel.style.display='block'});
 addEventListener('mousemove',e=>{if(!s)return;const b=box(e);Object.assign(sel.style,{left:b.x+'px',top:b.y+'px',width:b.w+'px',height:b.h+'px'})});
 addEventListener('mouseup',e=>{if(!s)return;const b=box(e);s=null;
  if(b.w<5||b.h<5){dim.style.display='block';sel.style.display='none';return}
  pywebview.api.done(b.x/innerWidth,b.y/innerHeight,b.w/innerWidth,b.h/innerHeight)});
}
</script></body></html>"""


class _OverlayApi:
    def __init__(self) -> None:
        self.result: tuple[float, float, float, float] | None = None
        self.picked: int | None = None
        self.screen = 0  # 어느 모니터의 덮개 창에서 골랐는지
        self.event = threading.Event()

    def done(self, x, y, w, h):
        self.result = (float(x), float(y), float(w), float(h))
        self.event.set()

    def pick(self, index):
        self.picked = int(index)
        self.event.set()

    def cancel(self):
        self.event.set()


class _ScreenApi:
    """모니터마다 띄운 덮개 창 하나의 화면 쪽 연결: 고르면 공용 결과에 '몇 번째 모니터'를 함께 적는다"""

    def __init__(self, shared: _OverlayApi, idx: int) -> None:
        self._shared, self._idx = shared, idx

    def done(self, x, y, w, h):
        self._shared.screen = self._idx
        self._shared.done(x, y, w, h)

    def pick(self, index):
        self._shared.screen = self._idx
        self._shared.pick(index)

    def cancel(self):
        self._shared.cancel()


def _logical_scale() -> float:
    """실제 픽셀 → 이 프로그램이 쓰는 창 좌표 배율(화면 배율을 모르는 프로그램이면 1보다 작다)"""
    try:
        with _mss() as sct:
            physical = _primary(sct)["width"]
        logical = user32.GetSystemMetrics(0)
        return logical / physical if physical else 1.0
    except Exception:
        return 1.0


def select_region(full: Image.Image, tip: str) -> Image.Image | None:
    """찍어 둔 전체 화면을 덮개 창에 보여 주고, 끌어서 고른 부분을 잘라 돌려준다. Esc면 None."""
    box = select_box(full, tip)
    if box is None:
        return None
    x, y, w, h = box
    return full.crop((x, y, x + w, y + h))


def _overlay(full: Image.Image, tip: str, mode: str = "region", rects: list[dict] | None = None) -> _OverlayApi:
    """찍어 둔 전체 화면을 화면 가득 덮는 창에 보여 주고, 고를 때까지 기다린다(주 모니터 하나)."""
    return _overlay_screens([{"img": full, "mon": None, "rects": rects or []}], tip, mode)


def _overlay_html(img: Image.Image, tip: str, mode: str, rects: list[dict]) -> str:
    import json

    preview = img.copy()
    preview.thumbnail((2560, 2560))
    buf = io.BytesIO()
    preview.save(buf, "JPEG", quality=85)
    src = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    from . import assets

    themes = assets.themes()
    colors = themes["dark"]["color"]  # 화면 색은 테마 토큰에서
    try:
        from .settings import Settings

        accent_id = Settings().get("accent")
    except Exception:
        accent_id = "sky"
    accent = (themes["accents"].get(accent_id) or next(iter(themes["accents"].values())))["dark"]["accent"]
    return (OVERLAY_HTML.replace("__SRC__", src).replace("__TIP__", tip).replace("__MODE__", mode)
            .replace("__RECTS__", json.dumps(rects or []))
            .replace("__BG__", colors["card"]).replace("__FG__", colors["text"]).replace("__ACCENT__", accent))


def _overlay_screens(screens: list[dict], tip: str, mode: str = "region") -> _OverlayApi:
    """screens: [{img, mon, rects}] — 모니터마다 덮개 창 하나(그 모니터를 찍은 그림을 보여 줌). 하나에서 고르면 모두 닫는다.
    모니터가 하나면 예전처럼 전체 화면 창, 여럿이면 각 모니터 자리에 맞춘 창(배율이 다른 모니터도 각자 0~1 비율로 고름)."""
    import webview

    shared = _OverlayApi()
    created = []
    scale = _logical_scale() if len(screens) > 1 else 1.0
    for i, sc in enumerate(screens):
        html = _overlay_html(sc["img"], tip, mode, sc["rects"])
        api = _ScreenApi(shared, i)
        # easy_drag=False: 테두리 없는 창은 기본으로 아무 데나 끌면 창이 움직인다(끌어서 고를 수 없게 됨)
        if len(screens) == 1:
            w = webview.create_window("영역 선택", html=html, js_api=api, fullscreen=True, frameless=True,
                                      easy_drag=False, on_top=True, focus=True)
        else:
            m = sc["mon"]
            w = webview.create_window("영역 선택", html=html, js_api=api, frameless=True, easy_drag=False, on_top=True,
                                      focus=m.get("primary", False), resizable=False,
                                      x=round(m["left"] * scale), y=round(m["top"] * scale),
                                      width=round(m["width"] * scale), height=round(m["height"] * scale))
        created.append(w)
    shared.event.wait(300)
    for w in created:
        try:
            w.destroy()
        except Exception:
            pass
    return shared


def _screens(mode: str, exclude_title: str | None = None) -> list[dict]:
    """덮개에 쓸 모니터별 그림·정보(·창 목록)"""
    mons = monitors()
    wins = windows(exclude_title) if mode == "window" else []
    out = []
    for m in mons if len(mons) > 1 else [next(x for x in mons if x["primary"]) if mons else None]:
        img = grab(monitor=m["index"]) if m else grab()
        size = (img.width, img.height)
        origin = (m["left"], m["top"]) if m else primary_origin()
        out.append({"img": img, "mon": m, "rects": _rects_in(wins, size, origin) if mode == "window" else []})
    return out


def select_box_all(tip: str) -> tuple[int, int, int, int] | None:
    """모든 모니터에서 끌어 고른 영역(x, y, 너비, 높이) — 화면 전체(가상 화면)의 실제 픽셀. Esc면 None."""
    screens = _screens("region")
    api = _overlay_screens(screens, tip)
    if not api.result:
        return None
    sc = screens[api.screen]
    x, y, w, h = api.result
    W, H = sc["img"].size
    ox, oy = (sc["mon"]["left"], sc["mon"]["top"]) if sc["mon"] else primary_origin()
    left, top = round(x * W), round(y * H)
    return ox + left, oy + top, round((x + w) * W) - left, round((y + h) * H) - top


def select_region_all(tip: str) -> Image.Image | None:
    """모든 모니터에서 끌어 고른 부분의 그림. Esc면 None"""
    screens = _screens("region")
    api = _overlay_screens(screens, tip)
    if not api.result:
        return None
    img = screens[api.screen]["img"]
    x, y, w, h = api.result
    W, H = img.size
    left, top = round(x * W), round(y * H)
    return img.crop((left, top, round((x + w) * W), round((y + h) * H)))


def select_window_all(tip: str, exclude_title: str | None = None) -> int | None:
    """모든 모니터에서 마우스를 올린 창(테두리)을 눌러 고른다. Esc면 None"""
    screens = _screens("window", exclude_title)
    api = _overlay_screens(screens, tip, "window")
    if api.picked is None:
        return None
    rects = screens[api.screen]["rects"]
    return rects[api.picked]["hwnd"] if 0 <= api.picked < len(rects) else None


def select_box(full: Image.Image, tip: str) -> tuple[int, int, int, int] | None:
    """끌어서 고른 영역(x, y, 너비, 높이) — full 그림의 실제 픽셀 기준. Esc면 None."""
    api = _overlay(full, tip)
    if not api.result:
        return None
    x, y, w, h = api.result
    W, H = full.size
    left, top = round(x * W), round(y * H)
    return left, top, round((x + w) * W) - left, round((y + h) * H) - top


def window_targets(full_size: tuple[int, int], origin: tuple[int, int], exclude_title: str | None = None) -> list[dict]:
    """덮개 창에서 고를 창들: 화면(full) 안에 보이는 부분을 0~1 비율로. 맨 위 창부터."""
    return _rects_in(windows(exclude_title), full_size, origin)


def _rects_in(wins: list[dict], full_size: tuple[int, int], origin: tuple[int, int]) -> list[dict]:
    W, H = full_size
    ox, oy = origin
    targets = []
    for w in wins:
        left, top, width, height = w["rect"]
        x0, y0 = max(left - ox, 0), max(top - oy, 0)
        x1, y1 = min(left - ox + width, W), min(top - oy + height, H)
        if x1 - x0 > 20 and y1 - y0 > 20:
            targets.append({"hwnd": w["hwnd"], "x": x0 / W, "y": y0 / H, "w": (x1 - x0) / W, "h": (y1 - y0) / H})
    return targets


def primary_origin() -> tuple[int, int]:
    with _mss() as sct:
        mon = _primary(sct)
        return mon["left"], mon["top"]


def select_window(full: Image.Image, tip: str, exclude_title: str | None = None) -> int | None:
    """마우스를 올린 창에 테두리를 보여 주고, 누른 창의 핸들을 돌려준다. Esc면 None."""
    targets = window_targets(full.size, primary_origin(), exclude_title)
    api = _overlay(full, tip, "window", targets)
    if api.picked is None or not 0 <= api.picked < len(targets):
        return None
    return targets[api.picked]["hwnd"]


# ---------- 클립보드 ----------

def copy_to_clipboard(img: Image.Image) -> bool:
    import win32clipboard

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    dib = buf.getvalue()[14:]  # BMP 파일 머리(14바이트)를 뺀 것이 DIB
    for _ in range(5):  # 다른 프로그램이 클립보드를 잡고 있으면 잠깐 뒤에 다시
        try:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32clipboard.CF_DIB, dib)
            finally:
                win32clipboard.CloseClipboard()
            return True
        except Exception:
            time.sleep(0.1)
    return False


# ---------- 전역 단축키 ----------

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY, WM_QUIT = 0x1, 0x2, 0x4000, 0x0312, 0x0012
HOTKEY_LABEL = "Ctrl+Alt+S"


class Hotkey:
    """Ctrl+Alt+<key>(기본 S)를 누르면 callback. 다른 프로그램이 이미 쓰고 있으면 등록에 실패하고 ok=False."""

    def __init__(self, callback: Callable[[], None], key: str = "S") -> None:
        self.callback = callback
        self.key = key.upper()
        self.thread_id = 0
        self.ok = False
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return self.ok
        self._ready.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="hotkey")
        self._thread.start()
        self._ready.wait(2)
        return self.ok

    def _loop(self) -> None:
        kernel32 = ctypes.windll.kernel32
        self.thread_id = kernel32.GetCurrentThreadId()
        self.ok = bool(user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord(self.key)))
        self._ready.set()
        if not self.ok:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                threading.Thread(target=self.callback, daemon=True).start()
        user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self._thread and self._thread.is_alive() and self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self._thread.join(2)
        self.ok = False
