"""실제 앱 창(pywebview + WebView2 + 빌드된 화면)으로 0단계 완료 기준을 확인한다.

- 시험 도구(10초 대기): 파일 넣기 → 실행 → 진행률 → 완료 캐릭터
- 실행 중 다른 화면으로 가도 작업이 계속됨
- 대표 테마(밝기마다 기본 테마 + 대비 여유가 가장 적은 테마)에서 화면의 모든 글자가 배경과 4.5:1 이상
  (설정 화면의 색 테마 미리보기 카드 포함). 모든 조합의 색 짝은 tests/test_theme_contrast.py 가 창 없이 잰다.
- 글꼴 조합 바꾸기

창을 직접 띄우므로 30초쯤 걸린다. 빼고 돌리려면: pytest -m "not e2e"
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from app.core import paths
from test_theme_contrast import hardest_combos

pytestmark = pytest.mark.e2e

# 화면에 보이는 모든 글자의 대비를 재는 스크립트. 배경은 조상 요소의 배경색을 겹쳐서 구한다.
AUDIT_JS = r"""
(() => {
  const parse = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const over = (top, under) => {
    const a = top.a + under.a * (1 - top.a);
    const mix = (k) => (top[k] * top.a + under[k] * under.a * (1 - top.a)) / (a || 1);
    return { r: mix("r"), g: mix("g"), b: mix("b"), a };
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const background = (el) => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const c = parse(getComputedStyle(e).backgroundColor);
      if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break; }
    }
    let result = { r: 255, g: 255, b: 255, a: 1 };
    for (const layer of layers.reverse()) result = over(layer, result);
    return result;
  };
  const visible = (el) => {
    const s = getComputedStyle(el);
    if (s.visibility === "hidden" || s.display === "none") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const failures = [];
  let checked = 0;
  const targets = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const n = walker.currentNode;
    if (n.textContent.trim() && n.parentElement) targets.add(n.parentElement);
  }
  document.querySelectorAll("input, select").forEach((el) => targets.add(el));
  for (const el of targets) {
    if (!visible(el) || el.closest(".drop-overlay")) continue;
    const fg = parse(getComputedStyle(el).color);
    const bg = background(el);
    const value = ratio(over(fg, bg), bg);
    checked++;
    if (value < 4.5) failures.push({ text: (el.textContent || el.value || "").trim().slice(0, 40), ratio: Math.round(value * 100) / 100, cls: el.className });
  }
  return JSON.stringify({ checked, failures });
})()
"""


def _titlebar_pixel(hwnd: int) -> str:
    """창 맨 위 제목 줄 한가운데쯤의 실제 화면 색(윈도우가 그린 것)."""
    import ctypes
    from ctypes import wintypes

    import mss

    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    with mss.mss() as m:
        img = m.grab({"left": r.left + 220, "top": r.top + 12, "width": 3, "height": 3})
        return "#%02X%02X%02X" % img.pixel(1, 1)


def wait_for(fn, timeout=15.0, interval=0.1):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError("기다리던 화면 상태가 오지 않음")


@pytest.fixture
def sample(tmp_path):
    folder = tmp_path / "시험 폴더 🎈"
    folder.mkdir()
    file = folder / "가족 여행 영상 🎉.mp4"
    file.write_bytes(b"not really a video")
    return file


def test_stage0_in_real_window(sample):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음: ui 폴더에서 npm run build")

    import webview

    from app.api import Api
    from app.main import create_window

    api = Api()
    window = create_window(api)
    report: dict = {"steps": [], "contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def click(selector):
        ok = js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()")
        assert ok, f"찾을 수 없음: {selector}"

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def step(name):
        report["steps"].append(name)

    def audit(label):
        time.sleep(0.35)  # 색 전환 효과(0.15초)가 끝나길 기다림
        result = json.loads(js(AUDIT_JS))
        report["contrast"][label] = result

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            assert exists(".corner-character .character-hello"), "홈 캐릭터"
            step("홈 화면, 왼쪽 메뉴 카테고리 8개")
            report["categories"] = js("document.querySelectorAll('[data-testid^=nav-cat-]').length")

            # 시험 도구 열기 (왼쪽 메뉴 → 기타 → 시험 도구)
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-demo_wait]"))
            click("[data-testid=nav-tool-demo_wait]")
            wait_for(lambda: exists("[data-testid=dropzone] .character-idle"))
            step("도구 화면: 빈 입력 영역에 기본 캐릭터")

            # 파일 넣기: 실제 끌어다 놓기와 같은 경로(파이썬 drop 처리기 → 화면 'drop' 이벤트)
            api._events.emit("drop", {"paths": [str(sample)]})
            wait_for(lambda: exists("[data-testid=file-list] li"))
            step("파일 넣기")

            # 실행 (기본값 10초)
            assert js("document.querySelector('[data-testid=opt-seconds]').value") == "10"
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=progress-area] .character-working"))
            wait_for(lambda: js("Number(document.querySelector('[role=progressbar]')?.getAttribute('aria-valuenow') || 0) > 0"))
            report["badge_running"] = js("document.querySelector('[data-testid=tray-badge]')?.textContent")
            step("실행: 진행률 막대, 작업 중 캐릭터, 작업 목록 배지")

            # 실행 중에 홈으로 이동 → 작업은 계속
            time.sleep(1.5)
            click("[data-testid=nav-home]")
            wait_for(lambda: exists(".home"))
            p1 = api.list_jobs()[0]["progress"]
            time.sleep(2)
            p2 = api.list_jobs()[0]["progress"]
            report["progress_while_away"] = [p1, p2, api.list_jobs()[0]["state"]]
            click("[data-testid=tray-button]")
            wait_for(lambda: exists("[data-testid=tray-panel] [data-state=running]"))
            step("다른 화면에서도 작업 계속 (작업 목록에 진행 중)")
            click("[data-testid=tray-button]")

            # 완료 기다리기 → 도구로 돌아가면 완료 캐릭터
            wait_for(lambda: api.list_jobs()[0]["state"] == "done", 20)
            click("[data-testid=nav-tool-demo_wait]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done] .character-done"))
            report["result_text"] = js("document.querySelector('[data-testid=result] h3').textContent")
            report["outputs"] = api.list_jobs()[0]["outputs"]
            report["elapsed"] = api.list_jobs()[0]["finished"] - api.list_jobs()[0]["started"]
            report["badge_after"] = js("document.querySelector('[data-testid=tray-badge]')?.textContent ?? null")
            step("완료: 완료 캐릭터 + 폴더 열기")

            # 대표 테마에서 글자 대비(설정 화면의 버튼으로 바꿈). 모든 조합의 색 짝은 tests/test_theme_contrast.py 가
            # 파이썬으로 재고, 여기서는 화면이 색을 제대로 쓰는지만 본다: 밝기마다 기본 테마(강조색 하나씩 돌아가며)와
            # 대비 여유가 가장 적은 테마. 설정 화면에는 모든 색 테마의 미리보기 카드가 펼쳐져 있어 함께 재진다.
            accents = list(api.bootstrap()["themes"]["accents"])
            hardest = hardest_combos()
            looks = [
                ("light", "default", accents[0]), ("light", *hardest["light"]),
                ("dark", "default", accents[1]), ("dark", *hardest["dark"]),
            ]
            report["looks"] = looks
            for mode, pid, accent in looks:
                click("[data-testid=nav-settings]")
                wait_for(lambda: exists("[data-testid=settings]"))
                click(f"[data-testid=theme-{mode}]")
                if not exists(f"[data-testid=palette-{pid}]"):  # 접혀 있으면 펼치기
                    click("[data-testid=look-toggle-palette]")
                click(f"[data-testid=palette-{pid}]")
                click(f"[data-testid=accent-{accent}]")
                wait_for(lambda: js("document.documentElement.dataset.palette") == pid and js("document.documentElement.dataset.mode") == mode)
                audit(f"{mode}/{pid}/{accent}/설정")
                click("[data-testid=nav-tool-demo_wait]")
                wait_for(lambda: exists("[data-testid=result]"))
                audit(f"{mode}/{pid}/{accent}/도구 결과")
                click("[data-testid=nav-home]")
                wait_for(lambda: exists(".home"))
                click("[data-testid=tray-button]")
                wait_for(lambda: exists("[data-testid=tray-panel]"))
                audit(f"{mode}/{pid}/{accent}/홈+작업 목록")
                click("[data-testid=tray-button]")
            step("대표 테마 4개 × 화면 3개 글자 대비")
            # 창 맨 위 제목 줄도 테마 색(마지막에 고른 다크 테마의 왼쪽 메뉴 바탕색). 윈도우 11 DWM
            from app.core import titlebar

            last_pid = looks[-1][1]
            last = next(p for p in api.bootstrap()["themes"]["palettes"] if p["id"] == last_pid)["dark"]["color"]["sidebar"]
            [hwnd] = titlebar.own_windows(window.title)
            seen = []  # 실패하면 화면에 실제로 보인 색을 알려 주려고

            def titlebar_ok():
                seen.append(_titlebar_pixel(hwnd))
                return seen[-1] == last

            try:
                report["titlebar"] = wait_for(titlebar_ok, 5)
            except TimeoutError:
                report["titlebar"] = f"{last} 이어야 하는데 화면은 {seen[-1]}"
            # 홈으로 오면 로고가 한 번 콩(앱 이름 움직임)
            click("[data-testid=nav-home]")
            report["brand_hop"] = wait_for(lambda: exists("[data-testid=brand] .brand-logo.hop"), 5)
            step("제목 줄 테마 색, 홈으로 올 때 로고 움직임")
            click("[data-testid=nav-settings]")
            click("[data-testid=look-toggle-font]")
            wait_for(lambda: exists("[data-testid=font-lab]"))
            click("[data-testid=font-lab]")
            wait_for(lambda: "IBM Plex Sans KR" in js("getComputedStyle(document.body).fontFamily"))
            # 화면에 쓰인 한글 조각(woff2)을 실제로 읽었는지(인터넷 없이 앱 안 파일에서)
            loaded = "[...document.fonts].some((f) => f.family.includes('IBM Plex Sans KR') && f.status === 'loaded')"
            wait_for(lambda: js(loaded))
            report["font_lab"] = js(loaded)
            click("[data-testid=font-pretendard]")
            if not exists("[data-testid=palette-default]"):
                click("[data-testid=look-toggle-palette]")
            click("[data-testid=palette-default]")
            step("글꼴 바꾸기")

            # 캐릭터 숨기기
            click("[data-testid=nav-settings]")
            wait_for(lambda: exists("[data-testid=toggle-character]"))
            click("[data-testid=toggle-character]")
            click("[data-testid=nav-home]")
            wait_for(lambda: exists(".home"))
            report["characters_when_hidden"] = js("document.querySelectorAll('main .character').length")
            step("캐릭터 숨기기")
        except Exception as exc:  # 창을 닫아야 테스트가 끝나므로 잡아서 보고
            report["error"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)

    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "error" not in report, report
    assert report["categories"] == 8
    assert report["badge_running"] == "1"
    p1, p2, state = report["progress_while_away"]
    assert state == "running" and p2 > p1, "다른 화면에 있는 동안에도 진행률이 올라야 함"
    assert report["result_text"] == "완료했어요"
    assert 9.5 <= report["elapsed"] <= 13, report["elapsed"]
    out = Path(report["outputs"][0])
    assert out.name == "가족 여행 영상 🎉_시험.txt" and out.parent == sample.parent and out.exists()
    assert report["badge_after"] is None
    assert len(report["contrast"]) == 4 * 3
    assert {pid for _, pid, _ in report["looks"]} - {"default"}, "대비 여유가 가장 적은 테마도 봐야 함"
    assert report["font_lab"] is True
    assert report["titlebar"] is True, report["titlebar"]
    assert report["brand_hop"] is True
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad
    assert min(v["checked"] for v in report["contrast"].values()) > 10
    assert report["characters_when_hidden"] == 0


# ---------------------------------------------------------------------------
# 글꼴 조합마다 화면이 넘치지 않는지(넓은 글꼴에서 줄이 패널 밖으로 나가거나 이름표가 세로로 접히던 문제).
# 설정 화면은 글꼴 전부, 도구 화면 전부는 실제로 재서 가장 넓은 글꼴 하나로.
# ---------------------------------------------------------------------------

OVERFLOW_JS = (Path(__file__).with_name("overflow_audit.js")).read_text(encoding="utf-8")
LONG = "아주 긴 이름의 가족 여행 기록 2026년 11월 27일 촬영본 최종 수정 (2)"


def _sample_files(folder: Path) -> dict[str, Path]:
    """도구 입력 종류마다 넣을 파일(긴 한글 이름). 키는 매니페스트 inputs 값."""
    import shutil

    from PIL import Image

    fx = Path(__file__).resolve().parents[1] / "fixtures"
    folder.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}

    def copy(key: str, src: Path) -> None:
        dst = folder / f"{LONG}{src.suffix}"
        if not dst.exists():
            shutil.copy2(src, dst)
        files[key] = dst

    copy("video/*", fx / "media" / "가족 여행 🎉.mp4")
    copy("audio/*", fx / "media" / "노래 샘플.mp3")
    copy(".pdf", fx / "docs" / "안내문 3쪽.pdf")
    copy(".docx", fx / "docs" / "여행 계획서.docx")
    copy(".hwp", fx / "docs" / "표 예제.hwp")
    copy(".hwpx", fx / "docs" / "표 예제.hwpx")
    copy(".xlsx", fx / "docs" / "가계부 11월.xlsx")
    copy(".pptx", fx / "docs" / "모임 안내 발표.pptx")
    copy(".dcm", fx / "images" / "가슴 CT 단면 🩻.dcm")
    copy(".alz", fx / "archives" / "normal.alz")
    image = folder / f"{LONG}.png"
    Image.new("RGB", (64, 48), (120, 160, 200)).save(image)
    files["image/*"] = image
    for ext, text in (
        (".txt", "안녕하세요 반갑습니다\n"),
        (".srt", "1\n00:00:01,000 --> 00:00:02,000\n안녕하세요\n"),
        (".csv", "이름,값\n가,1\n"),
    ):
        f = folder / f"{LONG}{ext}"
        f.write_text(text, encoding="utf-8")
        files[ext] = f
    files["inode/directory"] = folder
    files["*/*"] = files["video/*"]
    return files


def test_fonts_do_not_break_layout(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음: ui 폴더에서 npm run build")

    import webview

    from app.api import Api
    from app.main import create_window

    files = _sample_files(tmp_path / "넣을 파일")
    long_folder = tmp_path / ("저장할 곳 " + "아주 긴 폴더 이름 " * 6).strip()
    long_folder.mkdir()
    api = Api()
    api.set_settings({"download_folder": str(long_folder), "output_mode": "folder", "output_folder": str(long_folder), "theme": "light"})
    window = create_window(api)
    report: dict = {"problems": {}, "checked": 0, "widths": {}}
    tools = api.bootstrap()["tools"]
    family = {f["id"]: f["family"] for f in api.bootstrap()["themes"]["fonts"]}
    fonts = list(family)

    def js(code):
        return window.evaluate_js(code)

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def audit(label):
        result = json.loads(js(OVERFLOW_JS))
        report["checked"] += 1
        if any(result.values()):
            report["problems"][label] = result

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            window.resize(940, 640)  # 가장 작은 창 크기
            time.sleep(0.5)

            def use_font(font):
                click("[data-testid=nav-settings]")
                wait_for(lambda: exists("[data-testid=look-toggle-font]"))
                if not exists(f"[data-testid=font-{font}]"):
                    click("[data-testid=look-toggle-font]")
                click(f"[data-testid=font-{font}]")
                first = family[font].split(",")[0].strip().strip("'\"")
                wait_for(lambda: first in js("getComputedStyle(document.body).fontFamily"))
                wait_for(lambda: js("document.fonts.status === 'loaded'"), 10)
                time.sleep(0.4)

            # 글꼴마다 설정 화면(펼친 미리보기 카드 포함) + 긴 한글 줄의 폭
            for font in fonts:
                use_font(font)
                for toggle in ("palette", "font"):
                    if not exists(f"[data-testid=look-toggle-{toggle}][aria-expanded=true]"):
                        click(f"[data-testid=look-toggle-{toggle}]")
                time.sleep(0.2)
                audit(f"{font}/설정")
                js(f"(() => {{ const s = document.createElement('span'); s.id = 'width-probe'; s.textContent = {json.dumps(LONG * 2)};"
                   " s.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap'; document.querySelector('.main').append(s); })()")
                wait_for(lambda: js("document.fonts.status === 'loaded'"), 10)
                report["widths"][font] = js("(() => { const s = document.getElementById('width-probe'); const w = s.getBoundingClientRect().width; s.remove(); return w; })()")
            # 도구 화면 전부는 가장 넓은 글꼴로만(좁은 글꼴에서만 넘치는 화면은 없다)
            widest = max(report["widths"], key=report["widths"].get)
            report["widest"] = widest
            use_font(widest)
            for tool in tools:
                if not exists(f"[data-testid=nav-tool-{tool['id']}]"):
                    click(f"[data-testid=nav-cat-{tool['category']}]")
                wait_for(lambda: exists(f"[data-testid=nav-tool-{tool['id']}]"))
                click(f"[data-testid=nav-tool-{tool['id']}]")
                wait_for(lambda: exists(f"[data-testid=tool-{tool['id']}]"))
                sample = next((files[i] for i in tool.get("inputs", []) if i in files), None)
                if sample is not None and not js("document.querySelector('[data-testid=file-list]') !== null"):
                    api._events.emit("drop", {"paths": [str(sample)]})
                    time.sleep(0.8)
                time.sleep(0.15)
                audit(f"{widest}/{tool['id']}")
        except Exception as exc:  # 창을 닫아야 테스트가 끝나므로 잡아서 보고
            report["error"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)

    print(json.dumps(report, ensure_ascii=False, indent=1))
    assert "error" not in report, report["error"]
    assert report["checked"] == len(fonts) + len(tools)
    assert len(set(report["widths"].values())) > 1, "글꼴마다 폭이 달라야 함(글꼴이 실제로 바뀌었는지)"
    assert not report["problems"], report["problems"]


# ---------------------------------------------------------------------------
# 1단계: 자르기 화면(미리보기 재생·타임라인·구간 입력)과 이어붙이기 순서 바꾸기
# ---------------------------------------------------------------------------

SET_INPUT_JS = """
((selector, text) => {
  const el = document.querySelector(selector);
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  el.focus();
  setter.call(el, text);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.blur();
  return true;
})
"""


def test_stage1_media_screens(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음: ui 폴더에서 npm run build")
    from app.core import engines, media

    if engines.find("ffmpeg") is None:
        pytest.skip("FFmpeg 없음")

    import shutil

    import webview

    from app.api import Api
    from app.main import create_window

    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "media"
    work = tmp_path / "미디어 시험 🎬"
    work.mkdir()
    for f in fixtures.iterdir():
        shutil.copy2(f, work / f.name)
    mp4, mov, mp3 = work / "가족 여행 🎉.mp4", work / "회의 녹화.mov", work / "노래 샘플.mp3"

    api = Api()
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def open_tool(category, tool_id):
        if not exists(f"[data-testid=nav-tool-{tool_id}]"):
            click(f"[data-testid=nav-cat-{category}]")
        wait_for(lambda: exists(f"[data-testid=nav-tool-{tool_id}]"))
        click(f"[data-testid=nav-tool-{tool_id}]")
        wait_for(lambda: exists(f"[data-testid=tool-{tool_id}]"))

    def drop(*files):
        api._events.emit("drop", {"paths": [str(f) for f in files]})

    def player_ready():
        return js("(() => { const p = document.querySelector('[data-testid=player]'); return p && p.readyState >= 1 && p.duration > 0 ? p.duration : 0; })()")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)

            # 자르기: MOV, MP3 미리보기가 WebView2에서 열리는지
            open_tool("video", "media_trim")
            for f in (mov, mp3):
                drop(f)
                wait_for(lambda: exists("[data-testid=trim]"))
                report[f"preview_{f.suffix}"] = wait_for(player_ready, 15)
                click("[data-testid=file-list] li .icon-btn")  # 빼기
                wait_for(lambda: not exists("[data-testid=file-list]"))

            # MP4: 썸네일 띠, 구간 직접 입력, 정확하게 자르기
            drop(mp4)
            report["preview_.mp4"] = wait_for(player_ready, 15)
            wait_for(lambda: exists(".timeline-thumbs"), 20)
            wait_for(lambda: exists("[data-testid=seg-0-start]"))
            js(f"{SET_INPUT_JS}('[data-testid=seg-0-start]', '0:01.5')")
            js(f"{SET_INPUT_JS}('[data-testid=seg-0-end]', '3.5')")
            wait_for(lambda: js("document.querySelector('[data-testid=seg-0-end]').value") == "0:03.5")
            report["segment_style"] = js("document.querySelector('[data-testid=segment-0]').style.cssText")
            report["cut_zones"] = js("document.querySelectorAll('.cut-zone').length")
            # 재생: 앞쪽 잘릴 곳에서 눌러도 1.5초로 건너뛰고, 3.5초에서 멈춘다
            js(f"{SET_INPUT_JS}('[data-testid=trim-now]', '0:00.3')")
            js("document.querySelector('[data-testid=player]').muted = true")
            click("[data-testid=trim-play]")
            report["preview_jump"] = wait_for(lambda: js("(() => { const v = document.querySelector('[data-testid=player]'); return !v.paused && v.currentTime >= 1.5 ? v.currentTime : 0; })()"), 10)
            report["preview_stop"] = wait_for(lambda: js("(() => { const v = document.querySelector('[data-testid=player]'); return v.paused && v.currentTime > 3 ? v.currentTime : 0; })()"), 10)
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/자르기"] = json.loads(js(AUDIT_JS))
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 60)
            report["trim_outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]

            # 이어붙이기: 순서를 바꾸면 그 순서대로
            open_tool("video", "media_concat")
            drop(mp4, mov)
            wait_for(lambda: js("document.querySelectorAll('[data-testid=file-list] li').length") == 2)
            click("[data-testid=file-list] li:nth-child(2) [aria-label='위로']")
            wait_for(lambda: "회의" in js("document.querySelector('[data-testid=file-list] li .file-name').textContent"))
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 60)
            report["concat_outputs"] = [o for j in api.list_jobs() if j["tool_id"] == "media_concat" for o in j["outputs"]]

            # 볼륨 미리 듣기: 배율 0%로(소리 없이) WebAudio 경로가 재생되는지
            open_tool("audio", "audio_volume")
            drop(mp3)
            wait_for(lambda: exists("[data-testid=volume-preview]"))
            js(f"{SET_INPUT_JS}('[data-testid=opt-percent]', '0')")
            click("[data-testid=volume-preview]")
            report["preview_played"] = wait_for(
                lambda: js("(() => { const a = document.querySelector('.preview-row audio'); return a && !a.paused && a.currentTime > 0.3 && !a.error ? a.currentTime : 0; })()"), 10)
            click("[data-testid=volume-preview]")
        except Exception as exc:
            report["error"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()

    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "error" not in report, report
    assert abs(report["preview_.mp4"] - 6) < 0.2
    assert abs(report["preview_.mov"] - 4) < 0.2
    assert abs(report["preview_.mp3"] - 5) < 0.3
    assert "left: 25%" in report["segment_style"]
    assert report["cut_zones"] == 2  # 구간 앞뒤가 잘려 나갈 곳
    assert report["preview_jump"] < 2.5
    assert abs(report["preview_stop"] - 3.5) < 0.2
    assert report["preview_played"] > 0.3
    [trimmed] = [Path(p) for p in report["trim_outputs"]]
    assert trimmed.name == "가족 여행 🎉_자르기.mp4"
    assert abs(media.probe(trimmed)["duration"] - 2.0) <= 0.1
    [joined] = [Path(p) for p in report["concat_outputs"]]
    assert joined.name == "회의 녹화_이어붙이기.mov"  # 위로 올린 MOV가 첫 번째
    info = media.probe(joined)
    assert (info["width"], info["height"]) == (480, 270) and abs(info["duration"] - 10) < 0.2
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad


# ---------------------------------------------------------------------------
# 2단계: 다운로드 화면(인터넷 필요: pytest -m network)
# ---------------------------------------------------------------------------

@pytest.mark.network
def test_stage2_download_screen(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    from app.core import engines, media

    if engines.find("yt-dlp") is None:
        pytest.skip("yt-dlp 없음")

    import webview

    from app.api import Api
    from app.main import create_window

    api = Api()
    out = tmp_path / "받은 곳"
    api.set_settings({"output_mode": "folder", "output_folder": str(out)})
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def text(selector):
        return js(f"document.querySelector({json.dumps(selector)})?.textContent ?? null")

    def type_link(link):
        js(f"{SET_INPUT_JS}('[data-testid=link-input]', {json.dumps(link)})")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-download]")
            wait_for(lambda: exists("[data-testid=nav-tool-media_download]"))
            click("[data-testid=nav-tool-media_download]")

            # 처음 한 번 권리 안내
            wait_for(lambda: exists("[data-testid=rights-notice]"))
            report["notice"] = text("[data-testid=rights-notice] p")
            click("[data-testid=rights-ok]")
            wait_for(lambda: not exists("[data-testid=rights-notice]"))
            report["notice_saved"] = "download_rights" in api._settings.get("notices_seen")
            report["run_disabled_without_link"] = js("document.querySelector('[data-testid=run]').disabled")

            # 없는 영상: 이유를 보여 줌
            type_link("https://www.youtube.com/watch?v=BaW_jenozKc")
            wait_for(lambda: exists("[data-testid=info-error]"), 60)
            report["gone"] = text("[data-testid=info-error] strong")

            # 실제 영상: 정보 카드 → MP3 128k 받기
            type_link("https://www.youtube.com/watch?v=YE7VzlLtp-4")
            wait_for(lambda: exists("[data-testid=info-card]"), 60)
            report["card"] = text("[data-testid=info-card]")
            report["thumb"] = wait_for(lambda: js("document.querySelector('.media-thumb')?.naturalWidth ?? 0"), 20)
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/다운로드"] = json.loads(js(AUDIT_JS))
            click("[role=radio][aria-checked=false]:nth-child(2)")  # 소리만 (MP3)
            wait_for(lambda: exists("[aria-label='음질']"))
            js("[...document.querySelectorAll('[aria-label=음질] button')].find(b => b.textContent === '128kbps').click()")
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=progress-area]"), 10)
            report["progress_seen"] = wait_for(lambda: text("[data-testid=progress-area] .status-text"), 60)
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 300)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]

            # 설정의 엔진 업데이트 버튼: 이미 최신이면 그렇게 알려 줌
            click("[data-testid=nav-settings]")
            wait_for(lambda: exists("[data-testid=engine-update]"))
            click("[data-testid=engine-update]")
            report["update_toast"] = wait_for(lambda: text(".toast"), 120)
        except Exception as exc:
            report["error"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()

    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "error" not in report, report
    assert "권리" in report["notice"] and report["notice_saved"]
    assert report["run_disabled_without_link"] is True
    assert report["gone"] == "볼 수 없는 영상이에요"
    assert "Big Buck Bunny" in report["card"] and "9:57" in report["card"] and report["thumb"] > 0
    assert report["progress_seen"]
    [mp3] = [Path(p) for p in report["outputs"]]
    assert mp3 == out / "Big Buck Bunny.mp3"
    info = media.probe(mp3)
    assert info["acodec"] == "mp3" and abs(info["duration"] - 597) < 3
    assert report["update_toast"] in ("엔진이 이미 최신이에요.",) or report["update_toast"].startswith("엔진을 업데이트했어요")
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad


def test_stage2_failure_offers_update_and_retry(tmp_path, monkeypatch):
    """다운로드가 실패하면 '엔진 업데이트 후 다시 받기'가 뜨고, 누르면 업데이트한 뒤 같은 설정으로 다시 받는다.
    yt-dlp 실행과 업데이트는 흉내 낸다(인터넷 없이)."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.core import engines, updater, ytdlp
    from app.main import create_window

    calls = {"run": 0, "update": 0}
    real_run = engines.run

    def fake_run(engine_id, args, *, cancel, on_line=None, cwd=None, env=None):
        if engine_id != "yt-dlp":
            return real_run(engine_id, args, cancel=cancel, on_line=on_line, cwd=cwd, env=env)
        calls["run"] += 1
        if calls["run"] == 1:
            on_line("ERROR: unable to download video data: HTTP Error 403: Forbidden")
            return 1
        outdir = Path(args[args.index("-P") + 1])
        (outdir / "시험 영상.mp3").write_bytes(b"ID3")
        on_line("MHPROG|10|10|NA|NA|NA")
        return 0

    def fake_update(on_progress=None):
        calls["update"] += 1
        return {"ok": True, "updated": [{"id": "yt-dlp", "from": "2026.01.01", "to": "2026.11.23"}], "current": []}

    monkeypatch.setattr(engines, "run", fake_run)
    monkeypatch.setattr(engines, "find", lambda e: Path(f"C:/fake/{e}.exe"))
    monkeypatch.setattr(updater, "update_engines", fake_update)
    monkeypatch.setattr(updater, "engine_status", lambda: [])
    monkeypatch.setattr(ytdlp, "info", lambda url: {"kind": "video", "title": "시험 영상", "channel": "나", "duration": 3, "thumbnail": None, "heights": []})

    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "out"), "notices_seen": ["download_rights"]})
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-download]")
            wait_for(lambda: exists("[data-testid=nav-tool-media_download]"))
            click("[data-testid=nav-tool-media_download]")
            wait_for(lambda: exists("[data-testid=link-input]"))
            js(f"{SET_INPUT_JS}('[data-testid=link-input]', 'https://www.youtube.com/watch?v=abc')")
            wait_for(lambda: exists("[data-testid=info-card]"), 10)
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=failed]"), 20)
            report["error"] = js("document.querySelector('[data-testid=error] strong').textContent")
            click("[data-testid=update-retry]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 20)
            report["toast"] = wait_for(lambda: js("document.querySelector('.toast')?.textContent"), 5)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["error"] == "받지 못했어요"
    assert calls == {"run": 2, "update": 1}
    assert report["toast"] == "엔진을 업데이트했어요: yt-dlp 2026.11.23"
    assert [Path(p).name for p in report["outputs"]] == ["시험 영상.mp3"]


# ---------------------------------------------------------------------------
# 3단계: PDF 편집 화면, 한글 모드 표시, 처음 쓸 때 엔진 받기, 암호 파일 안내
# ---------------------------------------------------------------------------

def test_stage3_document_screens(tmp_path, monkeypatch):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import shutil

    import pymupdf
    import webview

    from app.api import Api
    from app.core import engines, hwp, updater
    from app.main import create_window

    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "docs"
    work = tmp_path / "문서 시험 📄"
    work.mkdir()
    for f in fixtures.iterdir():
        shutil.copy2(f, work / f.name)
    pdf3, locked, hwpfile = work / "안내문 3쪽.pdf", work / "암호 걸린 안내문.pdf", work / "표 예제.hwp"

    # 문서 엔진이 없는 PC처럼: 받기 버튼을 누르면 흉내 낸 설치가 끝난다
    installed = {"done": False}
    real_find = engines.find
    monkeypatch.setattr(engines, "find", lambda e: (
        real_find(e) if e not in updater.ON_DEMAND else (Path(f"C:/fake/{e}.exe") if installed["done"] else None)))

    def fake_install(ids, on_progress=None):
        for e in ids:
            if on_progress:
                on_progress(e, 50, 100)
        time.sleep(0.5)
        installed["done"] = True
        return {"ok": True, "installed": [{"id": e, "version": "1"} for e in ids]}

    monkeypatch.setattr(updater, "install_on_demand", fake_install)
    monkeypatch.setattr(hwp, "hancom_available", lambda: False)

    api = Api()
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def open_tool(tool_id):
        if not exists(f"[data-testid=nav-tool-{tool_id}]"):
            click("[data-testid=nav-cat-document]")
        wait_for(lambda: exists(f"[data-testid=nav-tool-{tool_id}]"))
        click(f"[data-testid=nav-tool-{tool_id}]")
        wait_for(lambda: exists(f"[data-testid=tool-{tool_id}]"))

    def drop(*files):
        api._events.emit("drop", {"paths": [str(f) for f in files]})

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)

            # PDF 편집: 두 파일 → 6쪽 썸네일, 첫 쪽 돌리고 둘째 쪽 빼기
            open_tool("pdf_edit")
            report["gate_on_pdf"] = exists("[data-testid=engine-gate]")
            drop(pdf3, pdf3)
            wait_for(lambda: js("document.querySelectorAll('[data-testid=page-grid] .page-card img').length") == 6, 20)
            click("[data-testid=rotate-0]")
            click("[data-testid=remove-1]")
            wait_for(lambda: js("document.querySelectorAll('[data-testid=page-grid] .page-card').length") == 5)
            report["rotated_style"] = js("document.querySelector('[data-testid=page-0] img').style.transform")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/PDF 편집"] = json.loads(js(AUDIT_JS))
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 30)
            report["pdf_outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]

            # 암호 걸린 PDF: 썸네일 자리에 이유
            click("[data-testid=again]")
            click("[data-testid=file-list] ~ .row .btn.ghost:last-child") if exists("[data-testid=file-list]") else None
            wait_for(lambda: not exists("[data-testid=file-list]"))
            drop(locked)
            wait_for(lambda: exists(".pdf-edit .error-text"), 10)
            report["locked_text"] = js("document.querySelector('.pdf-edit .error-text').textContent")

            # 한글 변환: 기본 모드 표시 → 엔진 받기 안내 → 받기 → 실행 가능
            open_tool("hwp_convert")
            wait_for(lambda: exists("[data-testid=hwp-mode]"))
            report["mode"] = js("document.querySelector('[data-testid=hwp-mode]').dataset.mode")
            report["mode_text"] = js("document.querySelector('[data-testid=hwp-mode] strong').textContent")
            wait_for(lambda: exists("[data-testid=engine-gate]"), 10)
            report["gate_items"] = js("[...document.querySelectorAll('.engine-list .engine-name')].map(e => e.textContent)")
            drop(hwpfile)
            wait_for(lambda: exists("[data-testid=file-list] li"))
            report["run_disabled_before"] = js("document.querySelector('[data-testid=run]').disabled")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/한글 변환"] = json.loads(js(AUDIT_JS))
            click("[data-testid=engine-install]")
            wait_for(lambda: not exists("[data-testid=engine-gate]"), 15)
            report["run_disabled_after"] = js("document.querySelector('[data-testid=run]').disabled")
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["gate_on_pdf"] is False  # PDF 도구는 받을 엔진이 없다
    assert report["rotated_style"] == "rotate(90deg)"
    [out] = [Path(p) for p in report["pdf_outputs"]]
    with pymupdf.open(out) as d:
        assert d.page_count == 5 and d[0].rotation == 90
    assert "암호" in report["locked_text"]
    assert report["mode"] == "basic" and report["mode_text"] == "기본 모드"
    assert report["gate_items"] == ["Java (JRE)", "LibreOffice", "H2Orestart"]
    assert report["run_disabled_before"] is True and report["run_disabled_after"] is False
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad


def test_stage3_hwp_basic_compare(tmp_path, monkeypatch):
    """기본 모드로 HWPX → PDF를 실제로 바꾸고, 결과 아래에 변환 전후 비교가 뜨는지(LibreOffice 필요)."""
    from app.core import engines, hwp

    if not (paths.UI_DIST / "index.html").is_file() or engines.find("libreoffice") is None or engines.find("h2orestart") is None:
        pytest.skip("ui/dist 또는 문서 엔진이 없음")
    import shutil

    import webview

    from app.api import Api
    from app.main import create_window

    monkeypatch.setattr(hwp, "hancom_available", lambda: False)
    src = tmp_path / "표 예제.hwpx"
    shutil.copy2(Path(__file__).resolve().parents[1] / "fixtures" / "docs" / "표 예제.hwpx", src)
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-document]")
            wait_for(lambda: exists("[data-testid=nav-tool-hwp_convert]"))
            click("[data-testid=nav-tool-hwp_convert]")
            wait_for(lambda: exists("[data-testid=hwp-mode]"))
            api._events.emit("drop", {"paths": [str(src)]})
            wait_for(lambda: exists("[data-testid=file-list] li"))
            wait_for(lambda: not js("document.querySelector('[data-testid=run]').disabled"), 10)
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 180)
            wait_for(lambda: js("document.querySelectorAll('[data-testid=hwp-compare] img').length") == 2, 20)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    assert "exception" not in report, report
    assert [Path(p).name for p in report["outputs"]] == ["표 예제_변환.pdf"]


# ---------------------------------------------------------------------------
# 4단계: 이름 일괄 변경 미리보기·되돌리기, 아이폰 사진 변환
# ---------------------------------------------------------------------------

def test_stage4_rename_and_heic(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import shutil

    import webview

    from app.api import Api
    from app.main import create_window

    work = tmp_path / "정리할 사진 📷"
    work.mkdir()
    for f in (Path(__file__).resolve().parents[1] / "fixtures" / "images").glob("*.heic"):
        shutil.copy2(f, work / f.name)
    originals = sorted(p.name for p in work.iterdir())
    api = Api()
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def open_tool(category, tool_id):
        if not exists(f"[data-testid=nav-tool-{tool_id}]"):
            click(f"[data-testid=nav-cat-{category}]")
        wait_for(lambda: exists(f"[data-testid=nav-tool-{tool_id}]"))
        click(f"[data-testid=nav-tool-{tool_id}]")
        wait_for(lambda: exists(f"[data-testid=tool-{tool_id}]"))

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            # 아이폰 사진 → JPG
            open_tool("image", "image_convert")
            api._events.emit("drop", {"paths": [str(p) for p in sorted(work.glob("*.heic"))]})
            wait_for(lambda: js("document.querySelectorAll('[data-testid=file-list] li').length") == 2)
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 60)
            report["converted"] = sorted(Path(o).name for j in api.list_jobs() for o in j["outputs"])

            # 이름 일괄 변경: 미리보기 → 실행 → 되돌리기
            open_tool("files", "file_rename")
            api._events.emit("drop", {"paths": [str(p) for p in sorted(work.glob("*.heic"))]})
            wait_for(lambda: js("document.querySelectorAll('[data-testid=rename-preview] li.changed').length") == 2, 10)
            report["preview"] = js("[...document.querySelectorAll('[data-testid=rename-preview] .new')].map(e => e.textContent)")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/이름 변경"] = json.loads(js(AUDIT_JS))
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 30)
            report["after_run"] = sorted(p.name for p in work.iterdir())
            report["list_after_run"] = js("[...document.querySelectorAll('[data-testid=file-list] .file-name')].map(e => e.textContent)")
            click("[data-testid=rename-undo]")
            wait_for(lambda: exists("[data-testid=undone]"), 10)
            report["after_undo"] = sorted(p.name for p in work.iterdir())
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["converted"] == ["아이폰 사진_변환.jpg", "아이폰 세로 사진_변환.jpg"]
    assert report["preview"] == ["아이폰 사진_01.heic", "아이폰 세로 사진_02.heic"]
    assert "아이폰 사진_01.heic" in report["after_run"]
    assert report["list_after_run"] == report["preview"]  # 목록도 새 이름으로
    assert [n for n in report["after_undo"] if n.endswith(".heic")] == originals
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad


# ---------------------------------------------------------------------------
# 5단계: 서명 그리기 → 자리 옮기기 → PDF에 넣기
# ---------------------------------------------------------------------------

DRAW_JS = """
(() => {
  const c = document.querySelector('[data-testid=sign-pad]');
  const r = c.getBoundingClientRect();
  const at = (fx, fy) => ({ clientX: r.left + r.width * fx, clientY: r.top + r.height * fy, pointerId: 7, bubbles: true });
  c.dispatchEvent(new PointerEvent('pointerdown', at(0.1, 0.7)));
  for (let i = 1; i <= 20; i++) c.dispatchEvent(new PointerEvent('pointermove', at(0.1 + i * 0.04, 0.7 - Math.sin(i / 3) * 0.4)));
  c.dispatchEvent(new PointerEvent('pointerup', at(0.9, 0.5)));
  return true;
})()
"""

MOVE_BOX_JS = """
(() => {
  const box = document.querySelector('[data-testid=sign-box]');
  const page = document.querySelector('[data-testid=sign-page]');
  const b = box.getBoundingClientRect(), p = page.getBoundingClientRect();
  const ev = (x, y) => ({ clientX: x, clientY: y, pointerId: 8, bubbles: true });
  box.dispatchEvent(new PointerEvent('pointerdown', ev(b.left + 5, b.top + 5)));
  page.dispatchEvent(new PointerEvent('pointermove', ev(b.left + 5 - p.width * 0.4, b.top + 5 - p.height * 0.5)));
  page.dispatchEvent(new PointerEvent('pointerup', ev(0, 0)));
  return box.style.left + ' ' + box.style.top;
})()
"""


def test_stage5_signature(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import shutil

    import pymupdf
    import webview

    from app.api import Api
    from app.main import create_window

    src = tmp_path / "계약서 📝.pdf"
    shutil.copy2(Path(__file__).resolve().parents[1] / "fixtures" / "docs" / "안내문 3쪽.pdf", src)
    api = Api()
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-document]")
            wait_for(lambda: exists("[data-testid=nav-tool-pdf_sign]"))
            click("[data-testid=nav-tool-pdf_sign]")
            # 1) 서명을 먼저 만들어 저장 → 2) PDF 넣기 → 3) 자리 정하기
            wait_for(lambda: exists("[data-testid=prepare-step] [data-testid=sign-pad]"), 10)
            js(DRAW_JS)
            wait_for(lambda: exists("[data-testid=sign-keep]"), 5)
            click("[data-testid=sign-keep]")
            wait_for(lambda: exists("[data-testid=sign-saved-item][aria-checked=true]"), 10)
            report["saved"] = len(list((paths.data_dir() / "signatures").glob("*.png")))
            api._events.emit("drop", {"paths": [str(src)]})
            wait_for(lambda: exists("[data-testid=sign-box] img"), 10)
            js(MOVE_BOX_JS)
            report["moved"] = wait_for(lambda: (lambda v: v if float(v.split()[0].rstrip("%")) < 30 else None)(
                js("(() => { const b = document.querySelector('[data-testid=sign-box]'); return b.style.left + ' ' + b.style.top; })()")), 5)
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/서명"] = json.loads(js(AUDIT_JS))
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 30)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    left, top = (float(v.rstrip("%")) for v in report["moved"].split())
    assert left < 30 and top < 40  # 왼쪽 위로 옮겨짐
    assert report["saved"] == 1  # 보관함에 남아 다음에도 쓸 수 있음
    [out] = [Path(p) for p in report["outputs"]]
    with pymupdf.open(out) as d:
        [info] = d[2].get_image_info()
        assert info["bbox"][0] < 0.3 * 595 and info["bbox"][1] < 0.4 * 842
        assert [len(p.get_image_info()) for p in d] == [0, 0, 1]
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad


# ---------------------------------------------------------------------------
# 5단계: 화면 캡처(전체·영역 선택 덮개 창) → 화살표 → 저장
# ---------------------------------------------------------------------------

def test_stage5_screen_capture(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview
    from PIL import Image

    from app.api import Api
    from app.main import create_window

    out = tmp_path / "캡처 모음"
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(out)})
    window = create_window(api)
    report: dict = {}

    def js(code, w=None):
        return (w or window).evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def canvas_size():
        return js("(() => { const c = document.querySelector('[data-testid=capture-canvas]'); return c && c.width > 10 ? [c.width, c.height] : null; })()")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-image]")
            wait_for(lambda: exists("[data-testid=nav-tool-screen_capture]"))
            click("[data-testid=nav-tool-screen_capture]")
            js("(() => { const s = [...document.querySelectorAll('[role=switch]')].find(b => b.getAttribute('aria-label') === '클립보드에도 복사'); if (s && s.getAttribute('aria-checked') === 'true') s.click(); })()")

            # 전체 화면
            click("[data-testid=capture-full]")
            report["full"] = wait_for(canvas_size, 15)

            # 영역 선택: 덮개 창에서 가운데 절반을 끌어 고른다
            click("[data-testid=capture-region]")
            wait_for(lambda: len(webview.windows) == 2, 15)
            overlay = webview.windows[-1]
            wait_for(lambda: overlay.evaluate_js("!!document.getElementById('sel')"), 15)
            # 고르는 동안 내 창(과 다른 창)은 그대로: 내리지 않고 찍기에서만 뺀다
            import ctypes

            from app.core import capture as _cap

            mine = _cap.own_windows(window.title)
            report["app_iconic"] = any(ctypes.windll.user32.IsIconic(h) for h in mine) if mine else None
            aff = ctypes.c_uint32()
            ctypes.windll.user32.GetWindowDisplayAffinity(mine[0], ctypes.byref(aff))
            report["app_excluded"] = aff.value == _cap.WDA_EXCLUDEFROMCAPTURE
            overlay.evaluate_js("""(() => {
              const W = innerWidth, H = innerHeight, ev = (t, x, y) => dispatchEvent(new MouseEvent(t, {clientX: x, clientY: y, bubbles: true}));
              ev('mousedown', W * 0.25, H * 0.25); ev('mousemove', W * 0.75, H * 0.75); ev('mouseup', W * 0.75, H * 0.75);
            })()""")
            wait_for(lambda: len(webview.windows) == 1, 15)
            report["region"] = wait_for(lambda: (lambda s: s if s and s != report["full"] else None)(canvas_size()), 15)

            # 창 선택: 덮개 화면에서 맨 위 창에 마우스를 올리면 테두리가 생기고, 누르면 그 창을 찍는다
            click("[data-testid=capture-window]")
            wait_for(lambda: len(webview.windows) == 2, 15)
            overlay = webview.windows[-1]
            wait_for(lambda: overlay.evaluate_js("typeof RECTS !== 'undefined'"), 15)
            report["window_targets"] = overlay.evaluate_js("RECTS.length")
            report["window_border"] = overlay.evaluate_js("""(() => {
              if (!RECTS.length) { pywebview.api.cancel(); return null; }
              const r = RECTS[0], x = (r.x + r.w / 2) * innerWidth, y = (r.y + r.h / 2) * innerHeight;
              dispatchEvent(new MouseEvent('mousemove', {clientX: x, clientY: y, bubbles: true}));
              const shown = document.getElementById('win').style.display === 'block';
              dispatchEvent(new MouseEvent('mousedown', {clientX: x, clientY: y, bubbles: true}));
              return shown;
            })()""")
            wait_for(lambda: len(webview.windows) == 1, 15)
            if report["window_targets"]:
                report["window"] = wait_for(lambda: (lambda s: s if s and s != report["region"] else None)(canvas_size()), 15)

            # 화살표 하나 그리고 저장
            js("""(() => {
              const c = document.querySelector('[data-testid=capture-canvas]'), r = c.getBoundingClientRect();
              const ev = (t, fx, fy) => c.dispatchEvent(new PointerEvent(t, {clientX: r.left + r.width * fx, clientY: r.top + r.height * fy, pointerId: 9, bubbles: true}));
              ev('pointerdown', 0.2, 0.2); ev('pointermove', 0.6, 0.5); ev('pointerup', 0.6, 0.5);
            })()""")
            wait_for(lambda: js("document.querySelector('[data-testid=run]') && !document.querySelector('[data-testid=run]').disabled"), 5)
            time.sleep(0.5)
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 30)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    fw, fh = report["full"]
    rw, rh = report["region"]
    assert abs(rw - fw / 2) <= 4 and abs(rh - fh / 2) <= 4  # 화면의 가운데 절반
    assert report["app_iconic"] is False and report["app_excluded"]  # 창은 내려가지 않고 찍기에서만 빠짐
    assert report["window_targets"] and report["window_border"]  # 마우스를 올린 창에 테두리
    assert report.get("window")
    [saved] = [Path(p) for p in report["outputs"]]
    assert saved.parent == out and saved.name.startswith("캡처 ") and saved.suffix == ".png"
    with Image.open(saved) as im:
        assert im.size == tuple(report["window"])


def test_stage5_text_count(tmp_path):
    """글자 수 세기는 실행 버튼 없이 화면에서 바로 센다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.main import create_window

    txt = tmp_path / "자기소개서.txt"
    txt.write_bytes("안녕하세요 저는\n미니입니다".encode("cp949"))
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def table():
        return js("[...document.querySelectorAll('[data-testid=count-table] tr')].map(r => r.cells[1].textContent)")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-text_count]"))
            click("[data-testid=nav-tool-text_count]")
            wait_for(lambda: exists("[data-testid=count-input]"))
            report["has_run"] = exists("[data-testid=run]")
            api._events.emit("drop", {"paths": [str(txt)]})
            report["counts"] = wait_for(lambda: (lambda v: v if v and v[0] != "0" else None)(table()), 10)
            report["contrast"] = json.loads(js(AUDIT_JS))
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps(report, ensure_ascii=False))
    assert "exception" not in report, report
    assert report["has_run"] is False
    # 공백 포함 13, 공백 제외 12, 단어 3, 줄 2, 한글 2바이트 기준 26·UTF-8 38(줄바꿈 1바이트 포함), 원고지 0.2매
    assert report["counts"] == ["13", "12", "3", "2", "26바이트", "38바이트", "약 0.2매"]
    assert not report["contrast"]["failures"]


def test_stage5_subtitle_editor(tmp_path):
    """자막을 만들고 결과 아래 편집 화면에서 고쳐 저장한다(음성 인식 모델 필요)."""
    from app.core import engines, speech

    if not (paths.UI_DIST / "index.html").is_file() or engines.find("model_whisper") is None:
        pytest.skip("ui/dist 또는 음성 인식 모델이 없음")
    import shutil

    import webview

    from app.api import Api
    from app.main import create_window

    src = tmp_path / "가족 영상 소리.wav"
    shutil.copy2(Path(__file__).resolve().parents[1] / "fixtures" / "media" / "한국어 말하기.wav", src)
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-speech]")
            wait_for(lambda: exists("[data-testid=nav-tool-subtitle_generate]"))
            click("[data-testid=nav-tool-subtitle_generate]")
            api._events.emit("drop", {"paths": [str(src)]})
            wait_for(lambda: exists("[data-testid=file-list] li"))
            wait_for(lambda: not js("document.querySelector('[data-testid=run]').disabled"), 10)
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=subtitle-editor] [data-testid=cue-0]"), 120)
            js(f"{SET_INPUT_JS}('[data-testid=cue-0]', '반가워요 여러분')")
            wait_for(lambda: not js("document.querySelector('[data-testid=subtitle-save]').disabled"), 5)
            click("[data-testid=subtitle-save]")
            time.sleep(1)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]
            report["contrast"] = json.loads(js(AUDIT_JS))
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    assert "exception" not in report, report
    [srt] = [Path(p) for p in report["outputs"]]
    cues = speech.parse_srt(srt.read_text(encoding="utf-8-sig"))
    assert cues[0].text == "반가워요 여러분" and len(cues) >= 3
    assert not report["contrast"]["failures"], report["contrast"]["failures"]


def test_stage5_zip_password_chars(tmp_path):
    """ZIP 암호 칸에는 영문·숫자·공백·기호만 들어간다(한글·큰따옴표는 입력되지 않음). 7Z는 한글이 된다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.main import create_window

    memo = tmp_path / "메모.txt"
    memo.write_text("장보기", encoding="utf-8")
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def pick(label):  # 버튼 모양 선택지
        assert js(f"""(() => {{ const b = [...document.querySelectorAll('[role=radio]')].find(e => e.textContent.startsWith({json.dumps(label)}));
                    if (!b) return false; b.click(); return true; }})()"""), label

    def type_in(text):  # 붙여 넣기처럼 한 번에 넣기(React가 알아채게)
        js(f"""(() => {{ const el = document.querySelector('[data-testid=opt-password]');
               Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, {json.dumps(text)});
               el.dispatchEvent(new Event('input', {{ bubbles: true }})); }})()""")

    def value():
        return js("document.querySelector('[data-testid=opt-password]').value")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-files]")
            wait_for(lambda: exists("[data-testid=nav-tool-file_archive]"))
            click("[data-testid=nav-tool-file_archive]")
            wait_for(lambda: exists(".sidebar"))
            api._events.emit("drop", {"paths": [str(memo)]})
            wait_for(lambda: exists("[data-testid=opt-password]"), 10)
            pick("압축하기")
            type_in('가족 Fam1!@"#')
            report["zip"] = wait_for(lambda: value() if value() != "" else None)
            pick("7Z")
            type_in('가족 Fam1!@"#')
            report["7z"] = wait_for(lambda: value() if "가족" in value() else None)
            pick("ZIP")  # 형식을 바꾸면 이미 적은 한글도 빠진다
            report["back_to_zip"] = wait_for(lambda: value() if "가족" not in value() else None)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps(report, ensure_ascii=False))
    assert "exception" not in report, report
    assert report["zip"] == " Fam1!@#"
    assert report["7z"] == "가족 Fam1!@#"
    assert report["back_to_zip"] == " Fam1!@#"


def test_stage6_unit_convert():
    """단위 변환: 실행 버튼 없이 바로 계산. 평↔㎡, 섭씨↔화씨, 분 → 시간 나누기, GB → MB(1024)."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.main import create_window

    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def set_value(selector, text, tag="HTMLInputElement"):
        js(f"""(() => {{ const el = document.querySelector({json.dumps(selector)});
               Object.getOwnPropertyDescriptor({tag}.prototype, 'value').set.call(el, {json.dumps(text)});
               el.dispatchEvent(new Event({json.dumps('change' if tag == 'HTMLSelectElement' else 'input')}, {{ bubbles: true }})); }})()""")

    def result(unit):
        return js(f"document.querySelector('[data-testid=unit-table] tr[data-unit={unit}] .unit-result')?.textContent")

    def case(cat, value, from_unit, unit):
        click(f"[data-testid=unitcat-{cat}]")
        wait_for(lambda: exists(f"[data-testid=unit-table] tr[data-unit={unit}]"))
        set_value("[data-testid=unit-from]", from_unit, "HTMLSelectElement")
        set_value("[data-testid=unit-value]", value)
        return wait_for(lambda: result(unit) if js("document.querySelector('[data-testid=unit-from]').value") == from_unit else None)

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-unit_convert]"))
            click("[data-testid=nav-tool-unit_convert]")
            wait_for(lambda: exists("[data-testid=unit-value]"))
            report["has_run"] = exists("[data-testid=run]")
            report["pyeong"] = case("area", "30", "pyeong", "m2")
            report["m2"] = case("area", "84", "m2", "pyeong")
            report["fahrenheit"] = case("temperature", "100", "c", "f")
            report["minus40"] = case("temperature", "-40", "f", "c")
            report["hours"] = case("time", "90", "min", "h")
            report["duration"] = js("document.querySelector('[data-testid=unit-duration]')?.textContent")
            report["gb"] = case("data", "1", "gb", "mb")
            report["geun"] = case("weight", "1", "geun_meat", "g")
            report["comma"] = case("length", "1,500", "m", "km")
            set_value("[data-testid=unit-value]", "열")
            report["bad"] = wait_for(lambda: not exists("[data-testid=unit-table]"))
            report["contrast"] = json.loads(js(AUDIT_JS))
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps(report, ensure_ascii=False))
    assert "exception" not in report, report
    assert report["has_run"] is False
    assert report["pyeong"] == "99.17355372"  # 30평 = 30 × 400/121 ㎡
    assert report["m2"] == "25.41"  # 84㎡ ≈ 25.41평
    assert report["fahrenheit"] == "212" and report["minus40"] == "-40"
    assert report["hours"] == "1.5" and report["duration"] == "= 1시간 30분"
    assert report["gb"] == "1,024" and report["geun"] == "600" and report["comma"] == "1.5"
    assert report["bad"] is True
    assert not report["contrast"]["failures"]


def test_stage6_encoding_preview(tmp_path):
    """인코딩 고치기: CP949 CSV를 넣으면 어떤 형식으로 읽었는지와 고친 뒤 앞부분을 바로 보여 준다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.main import create_window

    csv = tmp_path / "주소록 (엑셀).csv"
    csv.write_bytes("이름,전화\r\n홍길동,010-1234-5678\r\n".encode("cp949"))
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-text_encoding]"))
            click("[data-testid=nav-tool-text_encoding]")
            wait_for(lambda: exists(".sidebar"))
            api._events.emit("drop", {"paths": [str(csv)]})
            report["lines"] = wait_for(lambda: js("document.querySelector('[data-testid=encoding-lines]')?.textContent"), 10)
            report["text"] = js("document.querySelector('[data-testid=encoding-preview]').textContent")
            report["contrast"] = json.loads(js(AUDIT_JS))
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps(report, ensure_ascii=False))
    assert "exception" not in report, report
    assert report["lines"] == "이름,전화\n홍길동,010-1234-5678"
    assert "CP949 (EUC-KR)" in report["text"]
    assert not report["contrast"]["failures"]


def test_stage6_file_diff(tmp_path):
    """파일 비교: 2개를 넣으면 바로 다른 점이 보이고, 순서 바꾸기·엑셀 칸 비교·실행(결과 파일)까지."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import openpyxl
    import webview

    from app.api import Api
    from app.main import create_window

    a, b = tmp_path / "회의록 초안.txt", tmp_path / "회의록 최종 ✅.txt"
    a.write_bytes("참석: 5명\n안건: 예산\n결론: 보류\n".encode("cp949"))
    b.write_bytes("참석: 6명\n안건: 예산\n결론: 보류\n다음 회의: 금요일\n".encode("utf-8"))
    xa, xb = tmp_path / "가계부 10월.xlsx", tmp_path / "가계부 11월.xlsx"
    for path, food in ((xa, 52000), (xb, 61000)):
        wb = openpyxl.Workbook()
        wb.active.title = "지출"
        rows = [["항목", "금액"], ["식비", food], ["교통", 15000]] + [[f"기타{i}", 1000 * i] for i in range(1, 41)]
        if path == xb:
            rows.insert(10, ["간식", 8000])  # 11월에만 있는 행(아래 행이 밀림)
            wb.create_sheet("메모").append(["11월에 새로 만든 시트"])
        for r in rows:
            wb.active.append(r)
        wb.save(path)
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def text(selector):
        return js(f"document.querySelector({json.dumps(selector)})?.textContent ?? null")

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-files]")
            wait_for(lambda: exists("[data-testid=nav-tool-file_diff]"))
            click("[data-testid=nav-tool-file_diff]")
            wait_for(lambda: exists(".sidebar"))
            api._events.emit("drop", {"paths": [str(a)]})
            report["need_two"] = wait_for(lambda: "2개" in (js("document.body.textContent") or ""))
            api._events.emit("drop", {"paths": [str(b)]})
            report["summary"] = wait_for(lambda: text("[data-testid=diff-summary]"), 10)
            report["change_row"] = js("[...document.querySelectorAll('tr[data-row=change] .diff-add-mark')].map(e => e.textContent)")
            report["added_row"] = js("[...document.querySelectorAll('tr[data-row=add] .diff-b')].map(e => e.textContent)")
            click("[data-testid=diff-swap]")
            report["swapped"] = wait_for(lambda: (lambda s: s if s and "뺀 줄 1개" in s else None)(text("[data-testid=diff-summary]")), 10)
            report["a_label"] = text("[data-testid=diff-a]")
            report["contrast"] = json.loads(js(AUDIT_JS))
            click("[data-testid=diff-swap]")
            wait_for(lambda: "더한 줄 1개" in (text("[data-testid=diff-summary]") or ""), 10)
            click("[data-testid=run]")
            report["job"] = wait_for(lambda: api.list_jobs() and api.list_jobs()[0]["state"] == "done" and api.list_jobs()[0], 20)
            report["note"] = wait_for(lambda: text("[data-testid=job-note]"), 10)
            # 엑셀: 파일을 바꿔 넣는다
            click("[data-testid=again]")  # 새로 하기(넣은 파일 비움)
            wait_for(lambda: not exists("[data-testid=diff-view]"))
            api._events.emit("drop", {"paths": [str(xa), str(xb)]})
            # 엑셀: 두 시트를 표 두 개로 나란히(같은 행끼리 같은 높이), 시트 고르기, 다른 곳만 보기, 다음 다른 곳
            wait_for(lambda: exists("[data-testid=xd-pane-b] .xd-row"), 10)
            report["tabs"] = js("[...document.querySelectorAll('[data-testid=xd-tabs] button')].map(b => b.textContent)")
            report["sheet_summary"] = text("[data-testid=xd-sheet-summary]")
            report["changed_cells"] = js("['a','b'].map(s => [...document.querySelectorAll(`[data-testid=xd-pane-${s}] .xd-change .xd-d`)].map(e => e.textContent))")
            report["rows_a"] = js("[...document.querySelectorAll('[data-testid=xd-pane-a] .xd-row')].slice(0, 12).map(e => e.dataset.row + ':' + e.textContent)")
            report["rows_b"] = js("[...document.querySelectorAll('[data-testid=xd-pane-b] .xd-row')].slice(0, 12).map(e => e.dataset.row + ':' + e.textContent)")
            report["aligned"] = js("""(() => {
              const tops = (s) => [...document.querySelectorAll(`[data-testid=xd-pane-${s}] .xd-row`)].map(e => Math.round(e.getBoundingClientRect().top));
              return JSON.stringify(tops('a')) === JSON.stringify(tops('b')) && tops('a').length > 10;
            })()""")
            js("(() => { const a = document.querySelector('[data-testid=xd-pane-a]'); a.scrollTop = 300; a.dispatchEvent(new Event('scroll')); })()")
            report["scroll_sync"] = wait_for(lambda: js("document.querySelector('[data-testid=xd-pane-b]').scrollTop") or None, 5)
            report["scroll_a"] = js("document.querySelector('[data-testid=xd-pane-a]').scrollTop")
            report["excel_contrast"] = json.loads(js(AUDIT_JS))
            click("[data-testid=xd-next]")
            click("[data-testid=xd-next]")
            report["pos"] = wait_for(lambda: (lambda s: s if s and s.startswith("2") else None)(text("[data-testid=xd-pos]")), 5)
            report["current"] = js("[...document.querySelectorAll('[data-testid=xd-pane-b] .xd-cur')].map(e => e.textContent)")
            click("[data-testid=xd-only]")
            report["only_diff"] = wait_for(lambda: js("[...document.querySelectorAll('[data-testid=xd-pane-b] .xd-row')].map(e => e.dataset.row + ':' + e.textContent)") or None, 5)
            click("[data-testid=xd-tabs] button[data-sheet=메모]")
            report["memo"] = wait_for(lambda: (lambda s: s if s and "메모" in s else None)(text("[data-testid=xd-sheet-summary]")), 5)
            report["memo_rows"] = js("['a','b'].map(s => [...document.querySelectorAll(`[data-testid=xd-pane-${s}] .xd-row`)].map(e => e.dataset.row))")
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps(report, ensure_ascii=False, default=str))
    assert "exception" not in report, report
    assert report["summary"] == "바뀐 줄 1개 · 더한 줄 1개 · 뺀 줄 0개"
    assert report["change_row"] == ["6"] and report["added_row"] == ["다음 회의: 금요일"]
    assert "회의록 최종 ✅.txt" in report["a_label"]
    assert not report["contrast"]["failures"]
    assert Path(report["job"]["outputs"][0]).name == "회의록 초안_비교.html"
    assert "HTML" in report["note"]
    assert report["tabs"] == ["지출2곳", "메모새 시트"]
    assert report["sheet_summary"] == "'지출' 시트: 다른 곳 2개"
    assert report["changed_cells"] == [["52000"], ["61000"]]
    # 11월에만 있는 '간식' 행: 오른쪽은 초록 행, 왼쪽은 같은 높이의 빈 줄
    assert report["rows_b"][10] == "add:11간식8000" and report["rows_a"][10] == "gap:"
    assert report["rows_a"][11] == "same:11기타88000" and report["rows_b"][11] == "same:12기타88000"
    assert report["aligned"]
    assert report["scroll_sync"] == report["scroll_a"] > 0
    assert not report["excel_contrast"]["failures"], report["excel_contrast"]["failures"]
    assert report["pos"] == "2번째 / 2군데" and report["current"] == ["11간식8000"]
    assert report["only_diff"] == ["skip:같은 행 1개", "change:2식비61000", "skip:같은 행 8개", "add:11간식8000", "skip:같은 행 33개"]
    assert report["memo"] == "'메모' 시트가 새로 생겼어요" and report["memo_rows"] == [["gap"], ["add"]]


def test_stage6_program_uninstall(tmp_path, monkeypatch):
    """프로그램 강제 제거: 실제 창에서 가짜 프로그램(HKCU)으로 찾기 → 남은 것 찾기 → 확인 창 → 지우기 → 결과.
    실제로 설치된 프로그램은 목록으로 읽기만 한다(시험용 안전 장치로 가짜 이름만 지울 수 있음)."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import uuid
    import winreg

    import webview

    from app.api import Api
    from app.core import uninstall as u
    from app.main import create_window
    from tests.test_uninstall import HKCU_UNINSTALL, _delete_tree, _key_exists, purge, recycle_entries

    name = f"MiniHeavenTest_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(u.TEST_PREFIX_ENV, name)
    root = tmp_path / "시험 PC"
    install = root / f"{name} 앱"
    install.mkdir(parents=True)
    (install / "app.exe").write_bytes(b"MZ")
    monkeypatch.setattr(u, "_shortcut_dirs", lambda: [])
    monkeypatch.setenv("APPDATA", str(root / "Roaming"))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{HKCU_UNINSTALL}\\{name}") as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, f"{name} 고장 난 프로그램")
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(install))
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{install / "없는 제거.exe"}"')
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-etc]")
            wait_for(lambda: exists("[data-testid=nav-tool-program_uninstall]"))
            click("[data-testid=nav-tool-program_uninstall]")
            report["has_run"] = exists("[data-testid=run]")
            wait_for(lambda: js("document.querySelectorAll('.uninstall-row').length") > 0, 15)
            js(f"""(() => {{ const el = document.querySelector('[data-testid=uninstall-search]');
                   Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, {json.dumps(name)});
                   el.dispatchEvent(new Event('input', {{ bubbles: true }})); }})()""")
            report["rows"] = wait_for(lambda: (lambda n: n if n == 1 else None)(js("document.querySelectorAll('.uninstall-row').length")))
            report["badge"] = js("document.querySelector('.uninstall-row .pill.warn')?.textContent")
            click(".uninstall-row")
            wait_for(lambda: exists("[data-testid=uninstall-scan]"))
            report["problems"] = js("[...document.querySelectorAll('.uninstall-problems li')].length")
            click("[data-testid=uninstall-scan]")
            wait_for(lambda: exists("[data-testid=uninstall-items]"), 15)
            report["kinds"] = js("[...document.querySelectorAll('.uninstall-item')].map(e => e.dataset.kind)")
            click("[data-testid=uninstall-delete]")
            wait_for(lambda: exists("[data-testid=uninstall-confirm]"))
            report["focus_on_cancel"] = js("document.activeElement?.dataset.testid") == "uninstall-confirm-no"
            report["contrast"] = json.loads(js(AUDIT_JS))
            click("[data-testid=uninstall-confirm-yes]")
            wait_for(lambda: exists("[data-testid=uninstall-result]"), 30)
            report["outcomes"] = js("[...document.querySelectorAll('.uninstall-outcomes li')].map(e => e.dataset.outcome)")
            report["backup_button"] = exists("[data-testid=uninstall-backup]")
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    try:
        webview.start(drive, private_mode=True)
        print(json.dumps(report, ensure_ascii=False))
        assert "exception" not in report, report
        assert report["has_run"] is False and report["rows"] == 1 and report["badge"] == "고장"
        assert report["problems"] == 1  # 제거 프로그램 파일이 없음
        assert report["kinds"] == ["uninstall_key", "folder"]
        assert report["focus_on_cancel"] is True
        assert not report["contrast"]["failures"]
        assert report["outcomes"] == ["ok", "ok"] and report["backup_button"]
        assert not install.exists() and recycle_entries(install)
        assert not _key_exists(f"{HKCU_UNINSTALL}\\{name}")
    finally:
        _delete_tree(f"{HKCU_UNINSTALL}\\{name}")
        purge(root, under=True)


def _press_bar_start(webview, recbar, report):
    """녹화 막대가 '준비'로 뜨면(바로 찍지 않음) 막대의 [● 녹화 시작]을 누른다"""
    bar = wait_for(lambda: next((w for w in webview.windows if w.title == recbar.TITLE), None), 15)
    wait_for(lambda: bar.evaluate_js("document.body.className") == "ready", 10)
    report["bar_ready"] = True
    bar.evaluate_js("document.getElementById('go').click()")


def test_stage6_screen_record(tmp_path):
    """화면 녹화: 시작하면 앱 창이 내려가고 맨 위에 막대가 뜨며(녹화에는 안 찍히게 설정), 끝내면 저장되고 창이 돌아온다.
    찍은 영상은 시험이 끝나면 지운다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import ctypes
    import shutil
    from ctypes import wintypes

    import webview

    from app.api import Api
    from app.core import recbar, recorder
    from app.main import create_window

    user32 = ctypes.windll.user32
    out_dir = tmp_path / "녹화 결과"
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(out_dir)})
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def app_hwnd():
        """이 시험이 띄운 창(같은 제목의 실제 앱이 켜져 있어도 헷갈리지 않게 이 프로세스의 창만)"""
        import os

        found = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def visit(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value == window.title:
                    found.append(hwnd)
            return True

        user32.EnumWindows(proc(visit), 0)
        return found[0] if found else 0

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-image]")
            wait_for(lambda: exists("[data-testid=nav-tool-screen_record]"))
            click("[data-testid=nav-tool-screen_record]")
            report["encoder"] = wait_for(lambda: js("document.querySelector('[data-testid=record-encoder]')?.textContent"), 20)
            report["run_label"] = js("document.querySelector('[data-testid=run]')?.textContent")
            click("[data-testid=run]")
            _press_bar_start(webview, recbar, report)
            report["not_live_before"] = not recorder.live.is_set()  # 3·2·1 동안은 아직 안 찍음
            wait_for(lambda: recorder.live.is_set(), 20)
            time.sleep(1.5)
            report["minimized"] = bool(user32.IsIconic(app_hwnd()))
            bar = wait_for(lambda: user32.FindWindowW(None, recbar.TITLE), 10)
            affinity = wintypes.DWORD()
            user32.GetWindowDisplayAffinity(bar, ctypes.byref(affinity))
            report["bar_excluded"] = affinity.value == recbar.WDA_EXCLUDEFROMCAPTURE
            report["live_button"] = wait_for(lambda: exists("[data-testid=record-stop]"), 10)
            click("[data-testid=record-stop]")
            # 바로 저장하지 않고 확인 창: 미리 보기가 재생되고, [저장]을 눌러야 저장
            report["bar_gone"] = wait_for(lambda: not user32.FindWindowW(None, recbar.TITLE), 10)
            report["restored"] = wait_for(lambda: not user32.IsIconic(app_hwnd()), 10)
            wait_for(lambda: exists("[data-testid=record-review] video[src]"), 20)
            report["review_video"] = wait_for(lambda: js("(() => { const v = document.querySelector('[data-testid=record-review-video]'); return v && v.readyState >= 1 ? v.duration : null; })()"), 15)
            report["saved_before_ok"] = [o for j in api.list_jobs() for o in j["outputs"]]
            click("[data-testid=record-review-save]")
            report["job"] = wait_for(lambda: (lambda js_: js_ if js_ and js_[0]["state"] == "done" else None)(api.list_jobs()), 30)[0]
            report["note"] = wait_for(lambda: js("document.querySelector('[data-testid=job-note]')?.textContent"), 10)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            recorder.request_stop()
            window.destroy()

    try:
        webview.start(drive, private_mode=True)
        print(json.dumps({k: v for k, v in report.items() if k != "job"}, ensure_ascii=False))
        assert "exception" not in report, report
        assert "그래픽카드" in report["encoder"] or "CPU" in report["encoder"]
        assert report["run_label"] == "녹화 시작"
        assert report["minimized"] and report["bar_excluded"] and report["live_button"]
        assert report["bar_gone"] and report["restored"]
        assert report["bar_ready"] and report["not_live_before"]
        assert report["review_video"] and report["review_video"] > 1 and report["saved_before_ok"] == []
        out = Path(report["job"]["outputs"][0])
        assert out.suffix == ".mp4" and out.stat().st_size > 0
        assert "녹화를 저장했어요" in report["note"]
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)  # 찍힌 화면을 남기지 않는다



def test_record_region_quick_with_pause_and_gif(tmp_path):
    """꿀캠처럼: '영역 골라서 녹화' → 덮개 화면에서 끌어 고르면 바로 녹화, 영역 둘레 테두리(녹화에 안 찍힘),
    막대의 일시정지 동안은 안 찍힘, GIF로 저장(너비 480). 찍은 것은 시험이 끝나면 지운다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import ctypes
    import shutil
    from ctypes import wintypes

    import webview
    from PIL import Image

    from app.api import Api
    from app.core import media, recbar, recframe, recorder
    from app.main import create_window

    user32 = ctypes.windll.user32
    out_dir = tmp_path / "녹화 결과"
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(out_dir)})
    window = create_window(api)
    report: dict = {}

    def js(code, w=None):
        return (w or window).evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def frame_windows():
        found = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def visit(hwnd, _):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value.startswith(recframe.CLASS_NAME) and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True

        user32.EnumWindows(proc(visit), 0)
        return found

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-image]")
            wait_for(lambda: exists("[data-testid=nav-tool-screen_record]"))
            click("[data-testid=nav-tool-screen_record]")
            wait_for(lambda: exists("[data-testid=record-quick-region]"), 10)
            js("""(() => { const pick = (label, text) => { const g = [...document.querySelectorAll('[role=radiogroup]')].find(x => x.getAttribute('aria-label') === label);
                [...g.querySelectorAll('[role=radio]')].find(b => b.textContent.includes(text)).click(); };
                pick('저장 형식', 'GIF'); })()""")
            wait_for(lambda: js("!![...document.querySelectorAll('[role=radiogroup]')].find(x => x.getAttribute('aria-label') === 'GIF 크기')"), 5)
            js("""(() => { const g = [...document.querySelectorAll('[role=radiogroup]')].find(x => x.getAttribute('aria-label') === 'GIF 크기');
                [...g.querySelectorAll('[role=radio]')].find(b => b.textContent.includes('480')).click(); })()""")
            report["step"] = "quick"
            click("[data-testid=record-quick-region]")
            wait_for(lambda: len(webview.windows) == 2, 15)
            overlay = webview.windows[-1]
            wait_for(lambda: overlay.evaluate_js("!!document.getElementById('sel')"), 15)
            overlay.evaluate_js("""(() => {
              const W = innerWidth, H = innerHeight, ev = (t, x, y) => dispatchEvent(new MouseEvent(t, {clientX: x, clientY: y, bubbles: true}));
              ev('mousedown', W * 0.3, H * 0.3); ev('mousemove', W * 0.7, H * 0.7); ev('mouseup', W * 0.7, H * 0.7);
            })()""")
            report["step"] = "ready"
            wait_for(frame_windows, 10)  # 준비 상태에서도 영역 테두리
            _press_bar_start(webview, recbar, report)
            report["step"] = "live"
            wait_for(lambda: recorder.live.is_set(), 20)
            report["step"] = "frames"
            frames = wait_for(frame_windows, 10)
            report["frames"] = len(frames)
            aff = wintypes.DWORD()
            user32.GetWindowDisplayAffinity(frames[0], ctypes.byref(aff))
            report["frame_excluded"] = aff.value == recframe.WDA_EXCLUDEFROMCAPTURE
            report["step"] = "bar"
            bar = wait_for(lambda: user32.FindWindowW(None, recbar.TITLE), 10)
            report["bar"] = bool(bar)
            time.sleep(1.5)
            report["paused"] = recorder.toggle_pause()  # 막대의 일시정지와 같은 함수
            time.sleep(4)
            report["resumed"] = not recorder.toggle_pause()
            time.sleep(1.5)
            recorder.request_stop()
            report["step"] = "review"
            wait_for(lambda: exists("[data-testid=record-review-save]"), 30)
            click("[data-testid=record-review-save]")
            report["step"] = "job"
            report["job"] = wait_for(lambda: (lambda js_: js_ if js_ and js_[0]["state"] in ("done", "failed") else None)(api.list_jobs()), 60)[0]
            report["frames_gone"] = wait_for(lambda: not frame_windows(), 10)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            recorder.request_stop()
            window.destroy()

    try:
        webview.start(drive, private_mode=True)
        print(json.dumps({k: v for k, v in report.items() if k != "job"}, ensure_ascii=False))
        assert "exception" not in report, report
        assert report["job"]["state"] == "done", report["job"]["error"]
        assert report["frames"] == 4 and report["frame_excluded"] and report["bar"] and report["frames_gone"]
        assert report["paused"] and report["resumed"]
        [out] = [Path(p) for p in report["job"]["outputs"]]
        assert out.suffix == ".gif"
        with Image.open(out) as im:
            assert im.width <= 480 and im.n_frames > 5
        dur = media.probe(out)["duration"]
        assert 2 < dur < 5.5, dur  # 일시정지한 4초는 빠짐(찍은 건 약 3초 + 시작·끝 여유, 전체는 7초 넘음)
        assert not list(out_dir.glob("*.mkv"))  # 조각·중간 파일은 남지 않음
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)  # 찍힌 화면을 남기지 않는다

def test_stage6_text_speak(tmp_path):
    """음성 읽기: 글을 쓰고 '미리 듣기'를 누르면 소리가 나오고, '음성 만들기'로 파일이 생긴다(윈도우 기본 목소리)."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview

    from app.api import Api
    from app.core import tts
    from app.main import create_window

    if not any(v["lang"].startswith("ko") for v in tts.voices()):
        pytest.skip("윈도우 한국어 음성 없음")
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-speech]")
            wait_for(lambda: exists("[data-testid=nav-tool-text_speak]"))
            click("[data-testid=nav-tool-text_speak]")
            wait_for(lambda: exists("[data-testid=speak-text]"))
            js("""(() => { const el = document.querySelector('[data-testid=speak-text]');
                   Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, '안녕하세요. 미리 듣기 시험이에요.');
                   el.dispatchEvent(new Event('input', { bubbles: true })); })()""")
            report["run_label"] = wait_for(lambda: js("document.querySelector('[data-testid=run]')?.textContent"))
            click("[data-testid=speak-preview]")
            report["audio"] = wait_for(lambda: js("document.querySelector('[data-testid=speak-audio]')?.src"), 30)
            report["contrast"] = json.loads(js(AUDIT_JS))
            click("[data-testid=run]")
            report["job"] = wait_for(lambda: (lambda j: j if j and j[0]["state"] in ("done", "failed") else None)(api.list_jobs()), 60)[0]
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    print(json.dumps({k: v for k, v in report.items() if k != "job"}, ensure_ascii=False))
    assert "exception" not in report, report
    assert report["run_label"] == "음성 만들기"
    assert report["audio"].startswith("http://127.0.0.1:") and report["audio"].endswith(".wav")
    assert not report["contrast"]["failures"]
    assert report["job"]["state"] == "done", report["job"]["error"]
    assert Path(report["job"]["outputs"][0]).suffix == ".mp3"


# ---------------------------------------------------------------------------
# 영상 편집: 영상을 넣으면 구간·화면·속도·소리·저장 묶음, 음원이면 화면 묶음은 숨김 → 돌려서 저장
# ---------------------------------------------------------------------------

def test_video_edit_sections(tmp_path):
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import shutil

    import webview

    from app.api import Api
    from app.core import media
    from app.main import create_window

    fix = Path(__file__).resolve().parents[1] / "fixtures" / "media"
    video = tmp_path / "여행 🎬.mp4"
    song = tmp_path / "노래.mp3"
    shutil.copy2(fix / "가족 여행 🎉.mp4", video)
    shutil.copy2(fix / "노래 샘플.mp3", song)
    api = Api()
    window = create_window(api)
    report: dict = {"contrast": {}}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            click("[data-testid=nav-cat-video]")
            wait_for(lambda: exists("[data-testid=nav-tool-video_edit]"))
            click("[data-testid=nav-tool-video_edit]")
            api._events.emit("drop", {"paths": [str(song)]})
            wait_for(lambda: exists("[data-testid=edit-section-trim] [data-testid=trim]"), 15)
            report["song_sections"] = js("[...document.querySelectorAll('[data-testid^=edit-section-]')].map(e => e.dataset.testid.slice(13)).join(',')")
            api._events.emit("drop", {"paths": [str(video)]})
            wait_for(lambda: exists("[data-testid=edit-section-screen]"), 15)
            report["video_sections"] = js("[...document.querySelectorAll('[data-testid^=edit-section-]')].map(e => e.dataset.testid.slice(13)).join(',')")
            report["no_empty_note"] = js("!document.querySelector('[data-testid=edit-section-trim]').innerText.includes('고를 옵션이 없어요')")
            assert js("""(() => { const b = [...document.querySelectorAll('[data-testid=edit-section-screen] [role=radio]')]
                .find(x => x.textContent.includes('오른쪽 90')); if (!b) return false; b.click(); return true; })()""")
            for mode in ("light", "dark"):
                api.set_settings({"theme": mode})
                wait_for(lambda: js("document.documentElement.dataset.mode") == mode)
                time.sleep(0.4)
                report["contrast"][f"{mode}/영상 편집"] = json.loads(js(AUDIT_JS))
            click("[data-testid=run]")
            wait_for(lambda: exists("[data-testid=result][data-outcome=done]"), 60)
            report["outputs"] = [o for j in api.list_jobs() for o in j["outputs"]]
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps({k: v for k, v in report.items() if k != "contrast"}, ensure_ascii=False, indent=2))
    assert "exception" not in report, report
    assert report["song_sections"] == "trim,timing,sound"  # 음원이면 화면·저장(용량) 묶음 없음
    assert report["video_sections"] == "trim,screen,timing,sound,save"
    assert report["no_empty_note"]
    [out] = [Path(p) for p in report["outputs"]]
    src_info, info = media.probe(video), media.probe(out)
    assert (info["width"], info["height"]) == (src_info["height"], src_info["width"])  # 돌아감
    bad = {k: v["failures"] for k, v in report["contrast"].items() if v["failures"]}
    assert not bad, bad


def test_region_select_on_two_monitors(tmp_path, monkeypatch):
    """모니터가 두 대면 덮개 창이 모니터마다 하나씩 뜨고, 두 번째 모니터에서 고른 영역이 찍힌다.
    이 PC는 모니터가 하나라 화면을 왼쪽·오른쪽 절반의 '모니터 두 대'로 흉내 낸다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import threading

    import webview

    from app.api import Api
    from app.core import capture
    from app.main import create_window

    real = capture.grab()  # 주 모니터 전체(실제 픽셀)
    W, H = real.size
    half = W // 2
    fake = [
        {"index": 1, "left": 0, "top": 0, "width": half, "height": H, "primary": True, "name": ""},
        {"index": 2, "left": half, "top": 0, "width": W - half, "height": H, "primary": False, "name": ""},
    ]
    monkeypatch.setattr(capture, "monitors", lambda: fake)
    orig_grab = capture.grab
    monkeypatch.setattr(capture, "grab", lambda region=None, monitor=None: (
        orig_grab(region) if region else real.crop((0, 0, half, H)) if monitor == 1 else real.crop((half, 0, W, H)) if monitor == 2
        else real))
    api = Api()
    window = create_window(api)
    report: dict = {}

    def drive():
        try:
            t0 = time.time()
            while not window.evaluate_js("!!document.querySelector('.sidebar')") and time.time() - t0 < 30:
                time.sleep(0.2)
            res = {}
            threading.Thread(target=lambda: res.update(r=api.capture("region")), daemon=True).start()
            wait_for(lambda: len(webview.windows) == 3, 15)  # 앱 + 덮개 둘
            overlays = webview.windows[1:]
            for o in overlays:
                wait_for(lambda o=o: o.evaluate_js("!!document.getElementById('sel')"), 15)
            report["overlays"] = len(overlays)
            # 두 번째 모니터의 덮개에서 가운데 절반을 끌어 고른다
            overlays[1].evaluate_js("""(() => {
              const W = innerWidth, H = innerHeight, ev = (t, x, y) => dispatchEvent(new MouseEvent(t, {clientX: x, clientY: y, bubbles: true}));
              ev('mousedown', W * 0.25, H * 0.25); ev('mousemove', W * 0.75, H * 0.75); ev('mouseup', W * 0.75, H * 0.75);
            })()""")
            wait_for(lambda: "r" in res, 15)
            report["shot"] = res["r"] and (res["r"]["width"], res["r"]["height"])
            report["closed"] = wait_for(lambda: len(webview.windows) == 1, 10)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps(report, ensure_ascii=False))
    assert "exception" not in report, report
    assert report["overlays"] == 2 and report["closed"]
    w, h = report["shot"]
    assert abs(w - (W - half) / 2) <= 3 and abs(h - H / 2) <= 3  # 두 번째 모니터 크기의 절반


def test_paste_from_clipboard(tmp_path, monkeypatch):
    """클립보드에서 넣기: 그림 도구의 [클립보드에서 가져오기], 홈에서 Ctrl+V(끌어다 놓기처럼 추천), 화면 캡처에서 Ctrl+V(바로 열기).
    사용자의 실제 클립보드는 건드리지 않게 내용을 흉내 낸다."""
    if not (paths.UI_DIST / "index.html").is_file():
        pytest.skip("ui/dist 가 없음")
    import webview
    from PIL import Image

    from app.api import Api
    from app.core import clipboard
    from app.main import create_window

    monkeypatch.setattr(clipboard, "grab", lambda: Image.new("RGB", (160, 90), (40, 160, 90)))
    monkeypatch.setattr(clipboard, "status", lambda: {"image": True, "files": False})
    api = Api()
    window = create_window(api)
    report: dict = {}

    def js(code):
        return window.evaluate_js(code)

    def exists(selector):
        return js(f"!!document.querySelector({json.dumps(selector)})")

    def click(selector):
        assert js(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector

    ctrl_v = "dispatchEvent(new KeyboardEvent('keydown', {key: 'v', ctrlKey: true, bubbles: true}))"

    def drive():
        try:
            wait_for(lambda: exists(".sidebar"), 30)
            # 1) 홈에서 Ctrl+V → 끌어다 놓기처럼 쓸 수 있는 도구 추천
            js(ctrl_v)
            wait_for(lambda: exists("[data-testid=drop-result] .chip"), 10)
            report["home_chip"] = js("document.querySelector('[data-testid=drop-result] .chip').textContent")
            report["home_tools"] = js("document.querySelectorAll('[data-testid=drop-result] .card-grid > *').length")
            # 2) 그림 도구: [클립보드에서 가져오기] 단추
            click("[data-testid=nav-cat-image]")
            wait_for(lambda: exists("[data-testid=nav-tool-image_convert]"))
            click("[data-testid=nav-tool-image_convert]")
            wait_for(lambda: exists("[data-testid=paste-clipboard]"), 10)
            click("[data-testid=paste-clipboard]")
            wait_for(lambda: exists("[data-testid=file-list] li"), 10)
            report["tool_file"] = js("document.querySelector('[data-testid=file-list] li').textContent")
            # 3) 화면 캡처: Ctrl+V 로 바로 열려 표시를 그릴 수 있음
            click("[data-testid=nav-tool-screen_capture]")
            wait_for(lambda: exists("[data-testid=capture-clipboard]"), 10)
            js(ctrl_v)
            report["canvas"] = wait_for(lambda: js("(() => { const c = document.querySelector('[data-testid=capture-canvas]'); return c && c.width > 10 ? [c.width, c.height] : null; })()"), 15)
        except Exception as exc:
            report["exception"] = repr(exc)
        finally:
            window.destroy()

    webview.start(drive, private_mode=True)
    api._media.stop()
    print(json.dumps(report, ensure_ascii=False))
    assert "exception" not in report, report
    assert "클립보드 그림" in report["home_chip"] and report["home_tools"] > 0
    assert "클립보드 그림" in report["tool_file"]
    assert report["canvas"] == [160, 90]
