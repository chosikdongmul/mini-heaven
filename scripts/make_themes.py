"""색 테마 만들기: themes/palettes.json 을 다시 쓴다.

- '기본' 테마는 themes/light.json · dark.json · accents.json 값을 그대로 쓴다.
- 나머지는 Darkroom(같은 사람이 만든 바탕화면 위젯 앱) 테마의 카드·글자·강조색을 씨앗으로,
  미니프로그램천국의 토큰(--mh-*) 전부를 계산해 채운다. Darkroom 테마는 밝기가 하나뿐이라
  다른 밝기 판은 같은 색 계열로 만든다(밝기 '시스템 따라가기'가 모든 테마에서 되게).
- 글자색은 모든 바탕(강조색 옅은 바탕 포함)과 4.5:1 이 넘을 때까지 밝게/어둡게 밀어 맞춘다.

    .venv\\Scripts\\python scripts\\make_themes.py          # 다시 쓰기
    .venv\\Scripts\\python scripts\\make_themes.py --check  # 파일이 최신인지만 확인(시험에서 씀)
"""

from __future__ import annotations

import colorsys
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEMES = ROOT / "themes"
OUT = THEMES / "palettes.json"

MIN = 4.6  # 시험 기준 4.5 에 여유 조금
WHITE, BLACK = "#FFFFFF", "#000000"

# Darkroom themes/*.json 의 카드 색(rgba 의 rgb), 글자, 강조, 금색. native = Darkroom 원래 밝기
SEEDS = [
    ("darkroom-gray", "암실 회색", "차분한 회색에 주황", "dark", "#1C1C1E", "#F5F5F7", "#FFA857", "#F4B54D"),
    ("kodachrome", "코다크롬", "붉은 갈색에 노랑", "dark", "#381812", "#FFF1E2", "#FFCC33", "#FFCC33"),
    ("portra", "포트라", "따뜻한 살구빛", "dark", "#3A2822", "#FBEEE4", "#FFB38A", "#F6C36B"),
    ("cinestill", "시네스틸 800T", "밤거리 남색에 붉은 빛", "dark", "#0E182C", "#E8F0FF", "#FF7162", "#FFB35C"),
    ("ektachrome", "엑타크롬", "청록 바다에 주황", "dark", "#0A3034", "#E6FBF8", "#FFA05D", "#FFD166"),
    ("cyanotype", "시아노타입", "청사진 파랑", "dark", "#0E264E", "#EAF2FF", "#8FD0FF", "#FFD27A"),
    ("forest-slide", "숲 슬라이드", "짙은 숲에 금빛", "dark", "#18251F", "#EEF3E8", "#E2C158", "#E2C158"),
    ("blue-hour", "블루 아워", "해 질 녘 보라에 분홍", "dark", "#1F1D3C", "#F2EFFB", "#FF9FC6", "#FFC27A"),
    ("lomo", "로모", "진한 보라에 분홍", "dark", "#281234", "#F8ECFF", "#FF75CA", "#E8E15A"),
    ("warm-negative", "따뜻한 네거티브", "갈색 필름에 살구색", "dark", "#2E231D", "#F7EDE0", "#F0A979", "#F2B864"),
    ("silver-gelatin", "은염 인화", "흑백 사진의 은빛", "dark", "#181715", "#EEE8DC", "#D8C6A2", "#D8C6A2"),
    ("safelight", "안전등", "암실의 붉은 빛", "dark", "#140808", "#FF6B55", "#FFB199", "#FF9A6B"),
    ("midnight", "한밤", "새까만 바탕에 민트", "dark", "#000000", "#FFFFFF", "#7EE0C3", "#F4C35A"),
    ("frost", "서리", "맑은 하늘빛 흰색", "light", "#ECF0F6", "#12161D", "#265AB6", "#8B6000"),
    ("contact-sheet", "컨택트 시트", "인화지 흰색에 붉은 연필", "light", "#F7F5F0", "#1C1C1E", "#CA3D1A", "#A76E10"),
    ("polaroid", "폴라로이드", "크림색 종이", "light", "#FCF9F1", "#2A2522", "#C84F37", "#A8780F"),
]

# 성공·위험 글자의 바탕 색(테마마다 밝기에 맞춰 대비를 맞춘다). 경고는 테마의 금색
STATUS = {"light": {"success": "#17703F", "danger": "#B8322A"}, "dark": {"success": "#5DD39A", "danger": "#FF8A80"}}


# ---- 색 계산 ----------------------------------------------------------------

def _rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02X}" for c in rgb)


def mix(a: str, b: str, t: float) -> str:
    return _hex([x * (1 - t) + y * t for x, y in zip(_rgb(a), _rgb(b))])


def luminance(h: str) -> float:
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(h)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def push(fg: str, surfaces: list[str], toward: str, minimum: float = MIN) -> str:
    """fg 를 toward(흰색/검은색) 쪽으로 조금씩 밀어 모든 바탕과 대비가 minimum 이상이 되게.
    색이 탁해지지 않게 색상·채도는 두고 밝기(HSL 의 L)만 바꾼다."""
    hue, sat, light = hsl(fg)
    end = 1.0 if toward == WHITE else 0.0
    for i in range(201):
        c = fg if i == 0 else from_hsl(hue, sat, light + (end - light) * i / 200)
        if all(contrast(c, s) >= minimum for s in surfaces):
            return c
    raise ValueError(f"대비를 맞출 수 없음: {fg} on {surfaces}")


def hsl(h: str) -> tuple[float, float, float]:
    hue, light, sat = colorsys.rgb_to_hls(*_rgb(h))
    return hue, sat, light


def from_hsl(hue: float, sat: float, light: float) -> str:
    return _hex(colorsys.hls_to_rgb(hue, light, sat))


# ---- 한 밝기 판 만들기 --------------------------------------------------------

def _dark_surfaces(card: str, text: str) -> dict[str, str]:
    if luminance(card) < 0.004:  # 새까만 카드(한밤): 바탕을 검정으로 두고 카드를 조금 띄운다
        bg, card = card, mix(card, text, 0.08)
    else:
        bg = mix(card, BLACK, 0.38)
    return {
        "bg": bg,
        "sidebar": mix(bg, card, 0.5),
        "card": card,
        "cardHover": mix(card, text, 0.07),
        "field": mix(bg, card, 0.3),
        "border": mix(card, text, 0.15),
        "borderStrong": mix(card, text, 0.3),
        "track": mix(card, text, 0.11),
    }


def _light_surfaces(bg: str, text: str) -> dict[str, str]:
    card = mix(bg, WHITE, 0.75)
    return {
        "bg": bg,
        "sidebar": mix(bg, text, 0.04),
        "card": card,
        "cardHover": mix(card, text, 0.045),
        "field": card,
        "border": mix(card, text, 0.13),
        "borderStrong": mix(card, text, 0.3),
        "track": mix(card, text, 0.09),
    }


def _accent_set(mode: str, card: str, accent: str, accent_text: str, on_accent: str | None, soft: str | None):
    """강조색 한 벌: 단추 바탕(accent)·그 위 글자(onAccent)·강조 글자(accentText)·옅은 바탕(accentSoft)."""
    away = BLACK if mode == "light" else WHITE
    if on_accent is None:
        if mode == "light":
            accent = push(accent, [WHITE], BLACK)
            on_accent = WHITE
        else:
            dark_on = mix(accent, BLACK, 0.85)
            accent = push(accent, [dark_on], WHITE)
            on_accent = dark_on
    soft = soft or mix(card, accent, 0.12 if mode == "light" else 0.2)
    return {"accent": accent, "onAccent": on_accent, "accentText": accent_text, "accentSoft": soft}, away


def build_mode(mode: str, base: dict[str, str], theme_accent: str, gold: str, generic: dict) -> dict:
    """base: 바탕 색들 + text. 글자색은 대비를 맞추고, 강조색 6벌(테마 색 + 공용 5가지)을 붙인다."""
    away = BLACK if mode == "light" else WHITE
    defaults = json.loads((THEMES / f"{mode}.json").read_text(encoding="utf-8"))["color"]
    card = base["card"]
    accents: dict[str, dict[str, str]] = {}
    raw = {"theme": (theme_accent, theme_accent, None)}
    for aid, a in generic.items():
        raw[aid] = (a[mode]["accent"], a[mode]["accentText"], a[mode]["onAccent"])
    for aid, (acc, acc_text, on) in raw.items():
        accents[aid], _ = _accent_set(mode, card, acc, acc_text, on, None)

    status_raw = {"success": STATUS[mode]["success"], "warning": gold, "danger": STATUS[mode]["danger"]}
    soft_t = 0.12 if mode == "light" else 0.16
    softs = {f"{k}Soft": mix(card, v, soft_t) for k, v in status_raw.items()}
    strong_t = 0.3 if mode == "light" else 0.34
    diff = {
        "diffAdd": softs["successSoft"],
        "diffAddStrong": mix(card, status_raw["success"], strong_t),
        "diffDel": softs["dangerSoft"],
        "diffDelStrong": mix(card, status_raw["danger"], strong_t),
    }
    surfaces = [base[k] for k in ("bg", "sidebar", "card", "cardHover", "field")]
    surfaces += [a["accentSoft"] for a in accents.values()]
    status_surfaces = surfaces + list(softs.values())

    text = push(base["text"], status_surfaces + [diff["diffAddStrong"], diff["diffDelStrong"]], away)
    muted = push(mix(text, card, 0.36), status_surfaces, away)
    for a in accents.values():
        a["accentText"] = push(a["accentText"], surfaces, away)
    status = {k: push(v, status_surfaces, away) for k, v in status_raw.items()}

    color = {
        **{k: base[k] for k in ("bg", "sidebar", "card", "cardHover", "field", "border", "borderStrong")},
        "text": text,
        "textMuted": muted,
        "success": status["success"],
        "successSoft": softs["successSoft"],
        "warning": status["warning"],
        "warningSoft": softs["warningSoft"],
        "danger": status["danger"],
        "dangerSoft": softs["dangerSoft"],
        "track": base["track"],
        **{k: defaults[k] for k in ("shadow", "shadowStrong", "scrim", "media", "paper", "paperLine", "paperText")},
        **diff,
    }
    return {"color": color, "accents": accents}


def default_palette(light: dict, dark: dict, generic: dict) -> dict:
    def mode(m: str, file: dict) -> dict:
        accents = {"theme": dict(generic["sky"][m])}
        accents.update({aid: dict(a[m]) for aid, a in generic.items()})
        return {"color": dict(file["color"]), "accents": accents}

    return {
        "id": "default",
        "label": "기본",
        "desc": "미니프로그램천국 기본 색",
        "native": "both",
        "light": mode("light", light),
        "dark": mode("dark", dark),
    }


def film_palette(seed, generic: dict) -> dict:
    pid, label, desc, native, card, text, accent, gold = seed
    hue, sat, _ = hsl(card)
    if native == "dark":
        dark_base = {**_dark_surfaces(card, text), "text": text}
        # 밝은 판: 카드 색 계열의 아주 옅은 바탕 + 같은 계열의 짙은 글자
        light_bg = from_hsl(hue, min(sat, 0.32), 0.95)
        light_text = from_hsl(hue, min(sat, 0.4), 0.14)
        light_base = {**_light_surfaces(light_bg, light_text), "text": light_text}
    else:
        light_base = {**_light_surfaces(card, text), "text": text}
        # 어두운 판: 바탕 색 계열의 짙은 카드 + 원래 바탕 색을 글자로
        dark_card = from_hsl(hue, min(sat * 0.5, 0.3), 0.15)
        dark_base = {**_dark_surfaces(dark_card, card), "text": card}
    return {
        "id": pid,
        "label": label,
        "desc": desc,
        "native": native,
        "light": build_mode("light", light_base, accent, gold, generic),
        "dark": build_mode("dark", dark_base, accent, gold, generic),
    }


def build() -> dict:
    load = lambda name: json.loads((THEMES / f"{name}.json").read_text(encoding="utf-8"))
    generic = load("accents")
    palettes = [default_palette(load("light"), load("dark"), generic)]
    palettes += [film_palette(seed, generic) for seed in SEEDS]
    return {
        "_note": "scripts/make_themes.py 가 만든 파일입니다. 직접 고치지 말고 스크립트를 고쳐 다시 만드세요.",
        "palettes": palettes,
    }


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        if current != text:
            print("themes/palettes.json 이 최신이 아닙니다: scripts/make_themes.py 를 실행하세요")
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUT.relative_to(ROOT)}: 테마 {len(build()['palettes'])}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
