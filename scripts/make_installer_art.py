"""설치 프로그램(Inno Setup) 그림을 만든다: packaging/art/*.png

    .venv\\Scripts\\python scripts\\make_installer_art.py

- wizard-{light,dark}-<폭>.png : 환영·완료 쪽 왼쪽 큰 그림(164:314). 하늘(라이트)·밤하늘(다크) + 구름 + 인사하는 캐릭터
- small-<폭>.png               : 오른쪽 위 작은 그림(정사각형, 투명). 캐릭터 얼굴
- back-{light,dark}-<폭>.png   : 설치 창 바탕의 아주 옅은 구름(497:360, 투명)
색은 themes/light.json · dark.json · accents.json(하늘)에서, 캐릭터는 assets/character/*.svg 에서 가져온다.
캐릭터 그림을 바꾸면 다시 실행한다. 크기는 Inno Setup 6.7 도움말의 DPI 별 그림 칸 크기(100%·150%·250%).
"""

from __future__ import annotations

import io
import json
import math
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packaging" / "art"
LARGE = [(202, 386), (336, 643), (534, 1022)]
SMALL = [58, 97, 159]
BACK = [(596, 432), (994, 720), (1630, 1148)]
SS = 2  # 크게 그려서 줄이기(가장자리 부드럽게)


def tokens() -> dict:
    load = lambda n: json.loads((ROOT / "themes" / f"{n}.json").read_text(encoding="utf-8"))
    sky = load("accents")["sky"]
    return {"light": load("light")["color"], "dark": load("dark")["color"], "sky": sky}


def rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def mix(a, b, t: float):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def character(name: str, size: int) -> Image.Image:
    svg = ROOT / "assets" / "character" / f"{name}.svg"
    with pymupdf.open(stream=svg.read_bytes(), filetype="svg") as doc:
        page = doc[0]
        zoom = size / max(page.rect.width, page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=True)
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")


def gradient(w: int, h: int, top, bottom) -> Image.Image:
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        t = t * t * (3 - 2 * t)  # 부드럽게
        c = mix(top, bottom, t)
        for x in range(w):
            px[x, y] = c
    return img.convert("RGBA")


def cloud(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float, fill) -> None:
    """뭉게구름: 아래가 평평한 동그라미 여러 개."""
    for dx, dy, r in ((-0.9, 0.1, 0.55), (-0.35, -0.25, 0.75), (0.35, -0.1, 0.65), (0.9, 0.15, 0.5)):
        draw.ellipse([cx + (dx - r) * s, cy + (dy - r) * s, cx + (dx + r) * s, cy + (dy + r) * s], fill=fill)
    draw.rounded_rectangle([cx - 1.05 * s, cy, cx + 1.05 * s, cy + 0.55 * s], radius=0.28 * s, fill=fill)


def sparkle(draw: ImageDraw.ImageDraw, x: float, y: float, r: float, fill) -> None:
    pts = []
    for i in range(8):
        a = math.pi / 4 * i
        rr = r if i % 2 == 0 else r * 0.28
        pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    draw.polygon(pts, fill=fill)


def large(mode: str, w: int, h: int, t: dict) -> Image.Image:
    W, H = w * SS, h * SS
    sky = t["sky"][mode]
    if mode == "light":
        top, bottom = rgb(sky["accent"]), mix(rgb(sky["accentText"]), (255, 255, 255), 0.55)
        cloud_fill, star = (255, 255, 255, 120), (255, 255, 255, 230)
    else:
        top, bottom = mix(rgb(t["dark"]["bg"]), (0, 0, 0), 0.3), rgb(sky["accentSoft"])
        cloud_fill, star = (*rgb(sky["accentText"]), 40), (*rgb(t["dark"]["warning"]), 235)
    img = gradient(W, H, top, bottom)
    rnd = random.Random(7)
    # 반짝이(라이트는 흰 반짝임, 다크는 별)
    deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(deco)
    for _ in range(14 if mode == "dark" else 7):
        x, y = rnd.uniform(0.08, 0.92) * W, rnd.uniform(0.04, 0.5) * H
        sparkle(d, x, y, rnd.uniform(0.012, 0.03) * W, star)
    # 뒤쪽 구름 몇 개(흐리게)
    back = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    b = ImageDraw.Draw(back)
    for cx, cy, s in ((0.18, 0.2, 0.16), (0.86, 0.34, 0.13), (0.12, 0.78, 0.2), (0.9, 0.9, 0.22), (0.55, 0.97, 0.3)):
        cloud(b, cx * W, cy * H, s * W, cloud_fill)
    back = back.filter(ImageFilter.GaussianBlur(W * 0.006))
    img = Image.alpha_composite(img, back)
    img = Image.alpha_composite(img, deco)
    # 인사하는 캐릭터(가운데 조금 아래) + 발밑 그림자
    size = int(W * 0.74)
    ch = character("hello", size)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    cx, cy = W / 2, H * 0.6
    sd.ellipse([cx - size * 0.32, cy + size * 0.3, cx + size * 0.32, cy + size * 0.38], fill=(0, 0, 0, 50))
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(W * 0.02)))
    img.alpha_composite(ch, (int(cx - size / 2), int(cy - size / 2)))
    return img.resize((w, h), Image.LANCZOS).convert("RGB")


def small(size: int) -> Image.Image:
    face = character("face", size * SS * 2)
    bbox = face.getbbox()
    if bbox:
        face = face.crop(bbox)
    # 가장자리 여백 조금 두고 정사각형 가운데
    pad = int(max(face.size) * 0.08)
    side = max(face.size) + pad * 2
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.alpha_composite(face, ((side - face.width) // 2, (side - face.height) // 2))
    return canvas.resize((size, size), Image.LANCZOS)


def back(mode: str, w: int, h: int, t: dict) -> Image.Image:
    """설치 창 바탕: 오른쪽 아래 구석에 아주 옅은 구름(글자를 가리지 않게 투명도 낮게)."""
    W, H = w * SS, h * SS
    sky = t["sky"][mode]
    fill = (*rgb(sky["accent"]), 16 if mode == "light" else 22)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cloud(d, W * 0.86, H * 0.9, W * 0.12, fill)
    cloud(d, W * 0.66, H * 0.98, W * 0.09, fill)
    cloud(d, W * 0.96, H * 0.62, W * 0.06, fill)
    return img.filter(ImageFilter.GaussianBlur(W * 0.002)).resize((w, h), Image.LANCZOS)


def main() -> None:
    t = tokens()
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    for mode in ("light", "dark"):
        for w, h in LARGE:
            large(mode, w, h, t).save(OUT / f"wizard-{mode}-{w}.png", optimize=True)
        for w, h in BACK:
            back(mode, w, h, t).save(OUT / f"back-{mode}-{w}.png", optimize=True)
    for s in SMALL:
        small(s).save(OUT / f"small-{s}.png", optimize=True)
    total = sum(f.stat().st_size for f in OUT.glob("*.png"))
    print(f"{OUT.relative_to(ROOT)}: {len(list(OUT.glob('*.png')))}개, {total / 1024:.0f}KB")


if __name__ == "__main__":
    main()
