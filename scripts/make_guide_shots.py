"""사용 설명서(guide/guide.md) 그림 다시 찍기: 샘플 파일을 넣어 도구마다 화면을 만들고 앱 창만 찍는다(바탕화면은 찍지 않음).

    .venv\\Scripts\\python scripts\\make_guide_shots.py [출력 폴더] [장면 ...]

장면을 주면 그 장면만 찍는다(예: s05_trim s06_edit). 그림 폴더 그대로 쓰려면 출력 폴더에 guide\\img 를 적는다.

출력 폴더를 주지 않으면 guide\\img 에 덮어쓴다(폭 1200 WebP, 파일 이름은 guide.md 의 '그림:' 이름과 같음).
설정·결과는 임시 폴더에(사용자 설정을 건드리지 않음). 영상·음원 다운로드 화면은 인터넷이 필요하다.
앱 화면이 바뀌었거나 새 기능 칸을 넣을 때 쓴다. 글만 고칠 때는 필요 없다.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
import wave
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "guide" / "img"
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="mh-guide-"))
os.environ["MINIHEAVEN_HOME"] = str(TMP / "설정")
OUT.mkdir(parents=True, exist_ok=True)

import numpy as np  # noqa: E402
import webview  # noqa: E402

from app.api import Api  # noqa: E402
from app.core import capture, signatures  # noqa: E402
from app.main import create_window  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
SAMPLE = TMP / "샘플"
SAMPLE.mkdir()
# 샘플 영상에 쓸 사진: 시험용 아이폰 사진(HEIC, pillow-heif 샘플)을 JPG 로
import pillow_heif  # noqa: E402
from PIL import Image  # noqa: E402

pillow_heif.register_heif_opener()
Image.open(FIX / "images" / "아이폰 사진.heic").convert("RGB").save(TMP / "photo.jpg", quality=92)
files = {
    "video": ("media/가족 여행 🎉.mp4", "우리 강아지.mp4"),
    "song": ("media/노래 샘플.mp3", "노래 샘플.mp3"),
    "pdf": ("docs/안내문 3쪽.pdf", "계약서.pdf"),
    "heic": ("images/아이폰 사진.heic", "아이폰 사진.heic"),
    "voice": ("media/한국어 말하기.wav", "인터뷰 녹음.wav"),
}
S = {}
for key, (src, name) in files.items():
    S[key] = SAMPLE / name
    shutil.copy2(FIX / src, S[key])
# 보기 좋은 샘플 영상(만델브로 확대, 소리 포함) — 시험용 색 막대 대신
from app.core import engines  # noqa: E402

engines.capture("ffmpeg", ["-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-i", str(SAMPLE.parent / "photo.jpg"),
                           "-f", "lavfi", "-i", "sine=frequency=330:duration=12", "-filter_complex",
                           "[0:v]scale=1920:1440,zoompan=z='min(zoom+0.0006,1.2)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=360:s=1280x720:fps=30,format=yuv420p[v]",
                           "-map", "[v]", "-map", "1:a", "-t", "12", "-c:v", "libx264", "-preset", "fast", "-c:a", "aac", "-shortest",
                           str(S["video"])], timeout=300)
for i in range(1, 6):
    shutil.copy2(FIX / "images/아이폰 사진.heic", SAMPLE / f"IMG_20{i:02d}.heic")

# 3명 회의 녹음(앱의 자연스러운 목소리)
from app.core import supertonic  # noqa: E402

meeting = SAMPLE / "주간 회의 녹음.wav"
pieces = []
for voice, text in (("F1", "안녕하세요. 오늘 회의는 다음 달 출시 일정에 대해 이야기해 보려고 합니다."),
                    ("M1", "네, 개발 쪽은 기능은 거의 끝났고 시험만 남았습니다."),
                    ("F3", "디자인은 아이콘 몇 개만 더 그리면 될 것 같아요."),
                    ("F1", "좋아요. 그럼 출시는 다음 달 둘째 주 월요일로 잡겠습니다.")):
    a, sr = supertonic.speak(text, voice)
    n = int(len(a) * 16000 / sr)
    pieces += [np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a), np.zeros(9600)]
with wave.open(str(meeting), "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(16000)
    w.writeframes((np.clip(np.concatenate(pieces), -1, 1) * 32767).astype(np.int16).tobytes())

api = Api()
api.set_settings({
    "theme": "light", "output_mode": "folder", "output_folder": str(TMP / "결과"),
    "favorites": ["media_download", "spell_check", "calculator", "transcribe"],
    "recents": ["media_trim", "pdf_sign", "screen_capture", "file_rename"],
})
api.mark_notice("download_rights")
signatures.save(signatures.make_seal("홍길동")["image"])
window = create_window(api)
user32 = ctypes.windll.user32
report: dict = {"ok": [], "fail": {}}


def js(code):
    return window.evaluate_js(code)


def exists(sel):
    return js(f"!!document.querySelector({json.dumps(sel)})")


def wait_for(fn, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(0.15)
    raise TimeoutError(str(fn))


def click(sel):
    assert js(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); if (!e) return false; e.click(); return true; }})()"), sel


def set_value(sel, value, kind="input"):
    proto = {"input": "HTMLInputElement", "textarea": "HTMLTextAreaElement", "select": "HTMLSelectElement"}[kind]
    ev = "change" if kind == "select" else "input"
    assert js(f"""(() => {{ const e = document.querySelector({json.dumps(sel)}); if (!e) return false;
      Object.getOwnPropertyDescriptor({proto}.prototype, 'value').set.call(e, {json.dumps(value)});
      e.dispatchEvent(new Event('{ev}', {{ bubbles: true }})); return true; }})()"""), sel


def set_clock(sel, value):
    """시간 칸(ClockInput)은 칸을 벗어날 때 확정된다."""
    set_value(sel, value)
    js(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); e.focus(); e.blur(); }})()")


def home():
    click("[data-testid=nav-home]")
    wait_for(lambda: exists(".home"))


def open_tool(cat, tool):
    if not exists(f"[data-testid=nav-tool-{tool}]"):
        click(f"[data-testid=nav-cat-{cat}]")
        wait_for(lambda: exists(f"[data-testid=nav-tool-{tool}]"))
    click(f"[data-testid=nav-tool-{tool}]")
    time.sleep(0.5)


def drop(*paths):
    api._events.emit("drop", {"paths": [str(p) for p in paths]})


def scroll(sel, block="start"):
    js(f"document.querySelector({json.dumps(sel)})?.scrollIntoView({{block: '{block}'}})")


def hwnd():
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(h, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == os.getpid() and user32.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(h, buf, 256)
            if buf.value == window.title:
                found.append(h)
        return True

    user32.EnumWindows(proc(visit), 0)
    return found[0]


def shot(name):
    h = hwnd()
    user32.ShowWindow(h, 9)
    user32.SetForegroundWindow(h)
    time.sleep(0.9)
    img = capture.grab(capture.window_rect(h))
    small = img.convert("RGB").resize((1200, round(img.height * 1200 / img.width)), Image.LANCZOS)
    small.save(OUT / f"{name}.webp", "WEBP", quality=86, method=6)
    report["ok"].append(name)
    SHOTS[name] = img
    return img


def run_job_and_wait(timeout=300):
    click("[data-testid=run]")
    wait_for(lambda: exists("[data-testid=result]"), timeout)
    time.sleep(1.0)


SCENES = []
SHOTS: dict = {}


def scene(fn):
    SCENES.append(fn)
    return fn


@scene
def s01_home():
    home()
    time.sleep(1.2)
    return shot("01-홈")


@scene
def s02_search():
    home()
    set_value("[data-testid=search]", "다운")
    time.sleep(0.6)
    shot("02-도구-찾기")
    set_value("[data-testid=search]", "")


@scene
def s03_drop():
    home()
    drop(S["video"])
    wait_for(lambda: exists("[data-testid=drop-result]"))
    time.sleep(0.6)
    shot("03-파일을-끌어다-놓으면")


@scene
def s04_download():
    open_tool("download", "media_download")
    time.sleep(0.8)
    js("document.querySelector('[data-testid=clip-suggest] button[aria-label]')?.click()")  # 클립보드 링크 제안은 닫는다
    js("document.querySelectorAll('[data-testid=clip-suggest] button').forEach(b => { if (b.textContent.trim() === '' ) b.click(); })")
    set_value("[data-testid=link-input]", "https://www.youtube.com/watch?v=YE7VzlLtp-4")
    js("document.querySelector('[data-testid=link-input]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
    js("document.querySelector('[data-testid=link-input]').blur()")
    wait_for(lambda: exists("[data-testid=info-card]"), 60)
    time.sleep(2.0)
    if exists("[data-testid=clip-suggest]"):
        js("[...document.querySelectorAll('[data-testid=clip-suggest] button')].pop()?.click()")
        time.sleep(0.4)
    shot("04-영상-음원-다운로드")


@scene
def s05_trim():
    open_tool("video", "media_trim")
    drop(S["video"])
    wait_for(lambda: exists("[data-testid=trim]"), 20)
    time.sleep(2.5)
    # 앞뒤를 잘라 빗금(잘릴 곳)과 얇은 구간 선, 재생 위치 화살표가 보이게
    set_clock("[data-testid=seg-0-start]", "0:02.0")
    set_clock("[data-testid=seg-0-end]", "0:09.0")
    set_clock("[data-testid=trim-now]", "0:04.5")
    time.sleep(1.2)
    scroll("[data-testid=trim]")
    time.sleep(0.6)
    shot("05-영상-자르기")


@scene
def s06_edit():
    open_tool("video", "video_edit")
    drop(S["video"])
    wait_for(lambda: exists("[data-testid=edit-section-screen]"), 20)
    time.sleep(2.0)
    scroll("[data-testid=edit-section-screen]", "center")
    time.sleep(0.6)
    shot("06-영상-편집")


@scene
def s07_vocal():
    open_tool("audio", "vocal_separate")
    drop(S["song"])
    time.sleep(1.5)
    shot("07-보컬-분리")


@scene
def s08_pdf_edit():
    open_tool("document", "pdf_edit")
    drop(S["pdf"])
    wait_for(lambda: exists("[data-testid=page-grid] img"), 20)
    time.sleep(1.5)
    scroll("[data-testid=pdf-edit]")
    time.sleep(0.6)
    shot("08-PDF-편집")


@scene
def s09_sign():
    open_tool("document", "pdf_sign")
    wait_for(lambda: exists("[data-testid=sign-saved-item]"), 10)
    click("[data-testid=sign-saved-item]")
    drop(S["pdf"])
    wait_for(lambda: exists("[data-testid=sign-box] img"), 20)
    time.sleep(1.0)
    scroll("[data-testid=sign-page]", "center")
    time.sleep(0.6)
    shot("09-서명-도장")


@scene
def s10_image():
    open_tool("image", "image_convert")
    drop(S["heic"])
    time.sleep(1.5)
    shot("10-이미지-형식-변환")


@scene
def s11_capture():
    # 앞에서 찍은 홈 화면을 캡처 기록에 넣고, 그 위에 표시를 그린다(바탕화면은 찍지 않음)
    api._capture_result(SHOTS["01-홈"].convert("RGB"))
    open_tool("image", "screen_capture")
    wait_for(lambda: exists("[data-testid=capture-history-item]"), 10)
    click("[data-testid=capture-history-item]")
    wait_for(lambda: js("(() => { const c = document.querySelector('[data-testid=capture-canvas]'); return !!c && c.width > 50; })()"), 10)
    draw = """((kind, a, b) => {
      document.querySelector('[data-testid=annot-' + kind + ']')?.click();
      const c = document.querySelector('[data-testid=capture-canvas]');
      const r = c.getBoundingClientRect();
      const at = (p) => ({ clientX: r.left + r.width * p[0], clientY: r.top + r.height * p[1], pointerId: 3, bubbles: true, buttons: 1 });
      c.dispatchEvent(new PointerEvent('pointerdown', at(a)));
      for (let i = 1; i <= 8; i++) c.dispatchEvent(new PointerEvent('pointermove', at([a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8])));
      c.dispatchEvent(new PointerEvent('pointerup', at(b)));
      return true; })(%s, %s, %s)"""
    for kind, a, b in (("box", [0.28, 0.08], [0.72, 0.16]), ("arrow", [0.85, 0.42], [0.66, 0.30]), ("ruler", [0.30, 0.55], [0.70, 0.55])):
        time.sleep(0.3)
        js(draw % (json.dumps(kind), json.dumps(a), json.dumps(b)))
    time.sleep(0.8)
    scroll("[data-testid=capture-canvas]", "center")
    time.sleep(0.6)
    shot("11-화면-캡처")


@scene
def s12_record():
    open_tool("image", "screen_record")
    time.sleep(1.5)
    shot("12-화면-녹화")


@scene
def s13_transcribe():
    open_tool("speech", "transcribe")
    drop(meeting)
    wait_for(lambda: exists("#opt-speakers"), 10)
    set_value("#opt-speakers", "auto", "select")
    time.sleep(0.5)
    shot("13-받아쓰기-옵션")
    run_job_and_wait()
    wait_for(lambda: exists("[data-testid=speaker-names]"), 30)
    js("""(() => { const i = document.querySelectorAll('[data-testid=speaker-input]');
      const set = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })); };
      if (i[0]) set(i[0], '김팀장'); if (i[1]) set(i[1], '이개발'); if (i[2]) set(i[2], '박디자인'); })()""")
    scroll("[data-testid=result]")
    time.sleep(0.8)
    shot("14-받아쓰기-말한-사람")


@scene
def s15_subtitle():
    open_tool("speech", "subtitle_generate")
    drop(S["voice"])
    time.sleep(0.8)
    run_job_and_wait()
    wait_for(lambda: exists("[data-testid=subtitle-editor]"), 30)
    scroll("[data-testid=subtitle-editor]")
    time.sleep(0.8)
    shot("15-자막-만들고-고치기")


@scene
def s16_tts():
    open_tool("speech", "text_speak")
    scroll("[data-testid=speak-text]", "center")
    set_value("[data-testid=speak-text]", "안녕하세요. 미니프로그램천국의 음성 읽기예요. 글을 자연스러운 한국어 목소리로 읽어 MP3로 만들어 드려요.", "textarea")
    time.sleep(0.8)
    shot("16-음성-읽기")


@scene
def s17_spell():
    open_tool("etc", "spell_check")
    set_value("[data-testid=spell-text]", "오늘 회사에서 일이 너무많아서 힘들었다. 그래도 내일은 쉴수있으니까 괜찬아.\n띠어쓰기를 잘 안하면 읽기 어려워요. 어떻해 해야 할지 모르겠어요.", "textarea")
    click("[data-testid=spell-check]")
    wait_for(lambda: exists("[data-testid=spell-result]"), 60)
    time.sleep(0.6)
    scroll("[data-testid=spell-result]")
    time.sleep(0.5)
    shot("17-맞춤법-교정")


@scene
def s18_calc():
    open_tool("etc", "calculator")
    time.sleep(0.6)
    click("[data-testid=calc-mode-sci]")
    time.sleep(0.4)
    set_value("[data-testid=calc-expr]", "sin(30)+2^10×1.5%")
    time.sleep(0.6)
    shot("18-계산기-공학")
    click("[data-testid=calc-mode-percent]")
    time.sleep(0.4)
    for pid, v in (("of-a", "35000"), ("of-b", "15"), ("what-a", "80"), ("what-b", "62"), ("chg-a", "12000"), ("chg-b", "15000")):
        try:
            set_value(f"[data-testid=pct-{pid}]", v)
        except AssertionError:
            pass
    time.sleep(0.6)
    shot("19-계산기-퍼센트")


@scene
def s20_rename():
    open_tool("files", "file_rename")
    drop(*sorted(SAMPLE.glob("IMG_*.heic")))
    wait_for(lambda: exists("[data-testid=rename-preview]"), 15)
    time.sleep(0.8)
    scroll("[data-testid=rename-preview]", "center")
    time.sleep(0.5)
    shot("20-이름-일괄-변경")


@scene
def s23_diff():
    """파일 비교: 엑셀 두 개(직원 명부 1월·2월)를 나란히. 한 명 들어오고 한 명 나가고, 월급 한 칸이 바뀜."""
    import openpyxl

    people = [["이름", "부서", "월급", "입사일"], ["김민준", "영업", 3_200_000, "2020-03-02"], ["이서연", "개발", 4_200_000, "2019-07-15"],
              ["박지훈", "총무", 2_900_000, "2021-01-04"], ["최수아", "개발", 3_800_000, "2018-11-01"], ["정도윤", "영업", 3_050_000, "2022-05-09"],
              ["강하은", "디자인", 3_400_000, "2021-09-13"], ["조우진", "영업", 3_100_000, "2023-02-20"], ["윤서준", "개발", 4_000_000, "2020-08-17"],
              ["장예린", "총무", 2_800_000, "2024-01-02"], ["임시우", "디자인", 3_300_000, "2022-11-21"], ["한지민", "영업", 2_950_000, "2024-06-03"]]
    after = [list(r) for r in people]
    after[2][2] = 4_500_000                         # 이서연 월급
    after.insert(3, ["오하준", "개발", 3_600_000, "2026-02-02"])  # 새로 들어온 사람
    del after[5]                                    # 최수아 퇴사
    after[9][1] = "마케팅"                           # 장예린 부서
    paths = []
    for month, rows, memo in (("1월", people, "1월 기준"), ("2월", after, "2월 기준")):
        wb = openpyxl.Workbook()
        wb.active.title = "직원"
        for r in rows:
            wb.active.append(r)
        wb.create_sheet("메모").append([memo])
        path = SAMPLE / f"직원 명부 {month}.xlsx"
        wb.save(path)
        paths.append(path)
    open_tool("files", "file_diff")
    drop(*paths)
    wait_for(lambda: exists("[data-testid=xd-pane-b] .xd-row"), 15)
    time.sleep(0.6)
    click("[data-testid=xd-next]")
    time.sleep(0.4)
    scroll("[data-testid=xd]", "center")
    time.sleep(0.6)
    shot("23-파일-비교")


@scene
def s21_settings():
    click("[data-testid=nav-settings]")
    wait_for(lambda: exists("[data-testid=settings]"), 10)
    toggles = js("[...document.querySelectorAll('[data-testid^=look-toggle-]')].map(e => e.dataset.testid)")
    if toggles:
        click(f"[data-testid={toggles[0]}]")
        time.sleep(0.6)
        scroll(f"[data-testid={toggles[0]}]")
    time.sleep(0.6)
    shot("21-설정-테마")


@scene
def s22_dark():
    api.set_settings({"theme": "dark"})
    time.sleep(0.6)
    home()
    time.sleep(1.0)
    shot("22-다크-모드")
    api.set_settings({"theme": "light"})


def drive():
    try:
        wait_for(lambda: exists(".sidebar"), 40)
        h = hwnd()
        user32.MoveWindow(h, 60, 40, 1300, 860, True)
        time.sleep(1.0)
        only = set(sys.argv[2:])
        for fn in SCENES:
            if only and fn.__name__ not in only:
                continue
            try:
                fn()
            except Exception:
                report["fail"][fn.__name__] = traceback.format_exc()[-600:]
    finally:
        window.destroy()


webview.start(drive, private_mode=True)
api._media.stop()
print(json.dumps(report, ensure_ascii=False, indent=1))
