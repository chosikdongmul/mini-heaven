"""서명·도장 보관함과 이름 도장 만들기.

- 보관함: %APPDATA%\\MiniHeaven\\signatures\\<번호>.png (투명 배경 PNG). 한 번 만들면 다음에도 골라 쓴다.
- 이름 도장: 1~4글자를 빨간 원형·사각 도장으로. 글자 배치는 도장처럼(1~2자 세로 한 줄, 3자 오른쪽 한 줄+왼쪽 두 자, 4자 2×2를
  오른쪽 위부터 세로로). 글꼴은 윈도우에 들어 있는 바탕(없으면 맑은 고딕 굵게).
"""

from __future__ import annotations

import base64
import io
import os
import re
import time
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import paths

MAX_BYTES = 3 * 1024 * 1024
SEAL_RED = (192, 38, 45, 255)  # 인주 빨강
_FONTS = ["batang.ttc", "malgunbd.ttf", "malgun.ttf", "gulim.ttc"]


def folder() -> Path:
    d = paths.data_dir() / "signatures"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _png_from_data_url(data_url: str) -> bytes:
    if not isinstance(data_url, str) or not data_url.startswith("data:image/png;base64,"):
        raise ValueError("png 아님")
    try:
        data = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except ValueError as exc:  # binascii.Error 포함
        raise ValueError("base64 아님") from exc
    if len(data) > MAX_BYTES:
        raise ValueError("너무 큼")
    try:
        with Image.open(io.BytesIO(data)) as im:  # 진짜 그림인지
            if im.format != "PNG":
                raise ValueError("png 아님")
            im.verify()
    except (OSError, SyntaxError) as exc:  # UnidentifiedImageError는 OSError
        raise ValueError("그림 아님") from exc
    return data


def _to_data_url(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def listing() -> list[dict]:
    items = sorted(folder().glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"id": p.stem, "image": _to_data_url(p.read_bytes())} for p in items]


def save(data_url: str) -> dict:
    try:
        data = _png_from_data_url(data_url)
    except ValueError:
        return {"error": "bad_image"}
    sid = f"{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    (folder() / f"{sid}.png").write_bytes(data)
    return {"id": sid}


def export(data_url: str, dest: str | Path) -> dict:
    """서명·도장을 배경 없는 PNG 파일로 내보낸다(한글·워드에 그림으로 넣을 수 있게)."""
    try:
        data = _png_from_data_url(data_url)
    except ValueError:
        return {"error": "bad_image"}
    out = Path(dest)
    if out.suffix.lower() != ".png":
        out = out.with_name(out.name + ".png")
    out.write_bytes(data)
    return {"path": str(out)}


def delete(sid: str) -> bool:
    if not re.fullmatch(r"[\w-]{1,64}", sid or ""):
        return False
    p = folder() / f"{sid}.png"
    if p.is_file():
        p.unlink()
        return True
    return False


def _font(size: int) -> ImageFont.FreeTypeFont:
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in _FONTS:
        f = fonts_dir / name
        if f.is_file():
            try:
                return ImageFont.truetype(str(f), size)
            except OSError:
                continue
    return ImageFont.load_default(size)


def _draw_char(draw: ImageDraw.ImageDraw, ch: str, box: tuple[float, float, float, float]) -> None:
    """칸(box) 안에 글자 하나를 꽉 차게(칸 모양에 맞춰 늘려) 가운데에"""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    size = int(min(w, h) * 1.15)
    font = _font(size)
    l, t, r, b = font.getbbox(ch)
    gw, gh = max(r - l, 1), max(b - t, 1)
    layer = Image.new("L", (gw + 8, gh + 8), 0)
    ImageDraw.Draw(layer).text((4 - l, 4 - t), ch, font=font, fill=255)
    layer = layer.filter(ImageFilter.MaxFilter(max(3, size // 40 * 2 + 1)))  # 획을 굵게(도장처럼)
    layer = layer.resize((max(1, int(w * 0.9)), max(1, int(h * 0.9))), Image.LANCZOS)
    draw.bitmap((x0 + w * 0.05, y0 + h * 0.05), layer, fill=SEAL_RED)


def make_seal(text: str, shape: str = "circle") -> dict:
    """이름 도장 PNG(data URL). 1~4글자"""
    chars = [c for c in (text or "").strip() if not c.isspace()][:4]
    if not chars:
        return {"error": "seal_empty"}
    n = 400
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    border = 16
    if shape == "square":
        d.rounded_rectangle((10, 10, n - 10, n - 10), radius=28, outline=SEAL_RED, width=border)
        inner = (48, 48, n - 48, n - 48)
    else:
        d.ellipse((10, 10, n - 10, n - 10), outline=SEAL_RED, width=border)
        inner = (78, 78, n - 78, n - 78)  # 원 안에 들어가는 네모
    x0, y0, x1, y1 = inner
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    k = len(chars)
    if k == 1:
        cells = [inner]
    elif k == 2:  # 세로 한 줄
        cells = [(x0, y0, x1, my), (x0, my, x1, y1)]
    elif k == 3:  # 오른쪽 한 줄(첫 글자), 왼쪽 위아래(둘째·셋째)
        cells = [(mx, y0, x1, y1), (x0, y0, mx, my), (x0, my, mx, y1)]
    else:  # 2×2: 오른쪽 위 → 오른쪽 아래 → 왼쪽 위 → 왼쪽 아래
        cells = [(mx, y0, x1, my), (mx, my, x1, y1), (x0, y0, mx, my), (x0, my, mx, y1)]
    for ch, cell in zip(chars, cells):
        _draw_char(d, ch, cell)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return {"image": _to_data_url(buf.getvalue())}
