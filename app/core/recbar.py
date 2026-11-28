"""녹화 막대: 준비(● 녹화 시작 · 취소) → 3·2·1 → 녹화 중(● 00:12 Ⅱ 일시정지 ■ 끝내기).
윈도우의 '캡처에서 빼기'를 걸어 녹화 영상에는 안 나온다."""

from __future__ import annotations

import ctypes
import threading
from typing import Callable

TITLE = "미니프로그램천국 녹화 막대"
WDA_EXCLUDEFROMCAPTURE = 0x11

BAR_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;overflow:hidden;user-select:none;background:__BG__;color:__FG__;
font:14px 'Malgun Gothic',sans-serif}
#bar{display:flex;align-items:center;gap:10px;height:100%;padding:0 8px 0 14px;box-sizing:border-box;
border:1px solid __BORDER__;border-radius:10px}
#dot{width:10px;height:10px;border-radius:50%;background:__DANGER__;animation:b 1.2s infinite;flex:none}
body.paused #dot,body.ready #dot,body.count #dot{animation:none;background:__MUTED__}
@keyframes b{50%{opacity:.25}}
#t{font-variant-numeric:tabular-nums;font-weight:700;min-width:52px}
body.count #t{font-size:22px;min-width:28px;text-align:center}
#k{color:__MUTED__;font-size:12px;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
button{font:inherit;font-weight:700;border:0;border-radius:8px;padding:6px 12px;cursor:pointer;flex:none}
button:disabled{opacity:.5;cursor:default}
#pause,#cancel{color:__FG__;background:__FIELD__;border:1px solid __BORDER__}
#stop,#go{color:__ONACCENT__;background:__DANGER__}
body.ready #pause,body.ready #stop,body.count #pause,body.count #stop,body.count #go,body.rec #go,body.rec #cancel{display:none}
</style></head><body class="__STATE__"><div id="bar" class="pywebview-drag-region"><div id="dot"></div><span id="t">__READY__</span>
<span id="k">__KEY__</span><button id="go">__GO__</button><button id="cancel">__CANCEL__</button>
<button id="pause">__PAUSE__</button><button id="stop">__STOP__</button></div>
<script>
let acc=0, since=Date.now(), paused=false, state=document.body.className;
const t=document.getElementById('t'), pb=document.getElementById('pause'), go=document.getElementById('go');
const fmt=s=>(s>=3600?Math.floor(s/3600)+':':'')+String(Math.floor(s%3600/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');
setInterval(()=>{if(state!=='rec')return;const ms=acc+(paused?0:Date.now()-since);t.textContent=fmt(Math.floor(ms/1000))},250);
// 프로그램이 부른다: ready(준비) · count(3·2·1) · recording(녹화 중)
window.setState=(s,n)=>{state=s==='recording'?'rec':s;document.body.className=state;
 if(s==='count')t.textContent=n;
 if(s==='recording'){acc=0;since=Date.now();t.textContent='00:00'}};
go.onclick=()=>{go.disabled=true;pywebview.api.start()};
document.getElementById('cancel').onclick=()=>pywebview.api.stop();
pb.onclick=async()=>{pb.disabled=true;const p=await pywebview.api.pause();
 if(p&&!paused){acc+=Date.now()-since}else if(!p&&paused){since=Date.now()}
 paused=p;document.body.classList.toggle('paused',p);pb.textContent=p?'__RESUME__':'__PAUSE__';pb.disabled=false};
document.getElementById('stop').onclick=()=>{document.getElementById('stop').disabled=true;pb.disabled=true;pywebview.api.stop()};
</script></body></html>"""


class _BarApi:
    def __init__(self, on_stop: Callable[[], None], on_pause: Callable[[], bool] | None,
                 on_start: Callable[[], object] | None = None) -> None:
        self._on_stop = on_stop
        self._on_pause = on_pause
        self._on_start = on_start

    def start(self) -> None:
        if self._on_start:
            threading.Thread(target=self._on_start, daemon=True).start()

    def stop(self) -> None:
        threading.Thread(target=self._on_stop, daemon=True).start()

    def pause(self) -> bool:
        return bool(self._on_pause()) if self._on_pause else False


def _exclude_from_capture() -> None:
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if hwnd:
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)


def show(on_stop: Callable[[], None], stop_label: str, key_label: str, *, on_pause: Callable[[], bool] | None = None,
         pause_label: str = "", resume_label: str = "", box: tuple[int, int, int, int] | None = None,
         on_start: Callable[[], object] | None = None, ready: bool = False, ready_label: str = "", go_label: str = "",
         cancel_label: str = ""):
    """막대를 띄워 돌려준다(닫을 때 .destroy()). 창을 띄울 수 없으면 None.
    box(영역 녹화, 실제 픽셀)를 주면 그 영역 바로 아래(자리가 없으면 위)에 띄운다."""
    try:
        import webview

        from . import assets

        c = assets.themes()["dark"]["color"]
        accent = assets.themes()["accents"]
        on_accent = next(iter(accent.values()))["dark"].get("onAccent", c["text"])
        html = (BAR_HTML.replace("__BG__", c["card"]).replace("__FG__", c["text"]).replace("__BORDER__", c["border"])
                .replace("__DANGER__", c["danger"]).replace("__MUTED__", c["textMuted"]).replace("__ONACCENT__", on_accent)
                .replace("__FIELD__", c["field"]).replace("__STOP__", stop_label).replace("__KEY__", key_label)
                .replace("__PAUSE__", pause_label).replace("__RESUME__", resume_label)
                .replace("__STATE__", "ready" if ready else "rec").replace("__READY__", ready_label if ready else "00:00")
                .replace("__GO__", go_label).replace("__CANCEL__", cancel_label))
        if not on_pause:
            html = html.replace('<button id="pause">', '<button id="pause" style="display:none">')
        width, height = 400, 48
        user32 = ctypes.windll.user32
        screen_w = user32.GetSystemMetrics(0)
        x, y = max(0, (screen_w - width) // 2), 12
        if box:
            from .recframe import _scale

            # 모니터가 여러 대면 화면 전체(가상 화면) 안에서: 다른 모니터의 영역이면 그 옆에 뜬다
            vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
            vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
            s = _scale()
            bx, by, bw, bh = (round(v * s) for v in box)
            x = min(max(vx, bx + bw - width), max(vx, vx + vw - width))  # 영역 오른쪽 끝에 맞춤
            y = by + bh + 10 if by + bh + 10 + height <= vy + vh else max(vy, by - height - 10)
        window = webview.create_window(TITLE, html=html, js_api=_BarApi(on_stop, on_pause, on_start), width=width, height=height,
                                       x=x, y=y, frameless=True, on_top=True,
                                       resizable=False, easy_drag=True, focus=False)
        window.events.shown += _exclude_from_capture
        return window
    except Exception:
        return None
