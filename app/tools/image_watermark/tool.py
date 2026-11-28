"""워터마크(글자·로고)와 모자이크. 미리보기(화면)와 저장이 같은 함수(apply)를 쓴다."""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.core import images
from app.core.jobs import ToolError

SIZES = {"small": 0.035, "medium": 0.055, "large": 0.09}  # 짧은 변에 대한 글자 높이
BLOCKS = {"light": 0.012, "medium": 0.022, "strong": 0.04}  # 짧은 변에 대한 모자이크 칸 크기
FONTS = [r"C:\Windows\Fonts\malgunbd.ttf", r"C:\Windows\Fonts\malgun.ttf"]


def _font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for f in FONTS:
        if Path(f).is_file():
            return ImageFont.truetype(f, px)
    return ImageFont.load_default(px)


def _stamp(img: Image.Image, options) -> Image.Image:
    """워터마크 한 개(글자와 로고를 가로로)를 투명 그림으로 만든다."""
    short = min(img.size)
    height = max(10, int(short * SIZES.get(options.get("size"), SIZES["medium"])))
    parts: list[Image.Image] = []
    logo = options.get("logo") or ""
    if logo.startswith("data:image/"):
        mark = Image.open(io.BytesIO(base64.b64decode(logo.split(",", 1)[1]))).convert("RGBA")
        lh = int(height * 1.6)
        parts.append(mark.resize((max(1, int(mark.width * lh / mark.height)), lh), Image.Resampling.LANCZOS))
    text = (options.get("text") or "").strip()
    if text:
        font = _font(height)
        box = font.getbbox(text)
        layer = Image.new("RGBA", (box[2] - box[0] + height // 2, box[3] - box[1] + height // 2), (0, 0, 0, 0))
        fill, outline = ((255, 255, 255, 255), (0, 0, 0, 160)) if options.get("color", "white") == "white" else ((0, 0, 0, 255), (255, 255, 255, 160))
        ImageDraw.Draw(layer).text((height // 4 - box[0], height // 4 - box[1]), text, font=font, fill=fill,
                                   stroke_width=max(1, height // 18), stroke_fill=outline)
        parts.append(layer)
    if not parts:
        raise ToolError("no_watermark")
    gap = height // 3
    w = sum(p.width for p in parts) + gap * (len(parts) - 1)
    h = max(p.height for p in parts)
    stamp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for p in parts:
        stamp.alpha_composite(p, (x, (h - p.height) // 2))
        x += p.width + gap
    alpha = stamp.getchannel("A").point(lambda a: a * int(options.get("opacity") or 60) // 100)
    stamp.putalpha(alpha)
    return stamp


def _watermark(img: Image.Image, options) -> Image.Image:
    base = img.convert("RGBA")
    stamp = _stamp(base, options)
    margin = int(min(base.size) * 0.03)
    pos = options.get("position", "br")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))  # paste는 그림 밖으로 나간 부분을 알아서 잘라 준다
    if pos == "tile":
        rotated = stamp.rotate(30, expand=True, resample=Image.Resampling.BICUBIC)
        step_x, step_y = rotated.width + margin * 3, rotated.height + margin * 3
        for row, y in enumerate(range(-rotated.height // 2, base.height, step_y)):
            for x in range(-rotated.width // 2 + (row % 2) * step_x // 2, base.width, step_x):
                overlay.paste(rotated, (x, y), rotated)
        return Image.alpha_composite(base, overlay)
    W, H = base.size
    xy = {
        "br": (W - stamp.width - margin, H - stamp.height - margin),
        "bl": (margin, H - stamp.height - margin),
        "tr": (W - stamp.width - margin, margin),
        "center": ((W - stamp.width) // 2, (H - stamp.height) // 2),
    }.get(pos, (W - stamp.width - margin, H - stamp.height - margin))
    overlay.paste(stamp, (max(0, xy[0]), max(0, xy[1])), stamp)
    return Image.alpha_composite(base, overlay)


def _mosaic(img: Image.Image, options) -> Image.Image:
    regions = options.get("regions") or []
    if not regions:
        raise ToolError("no_regions")
    out = img.copy()
    W, H = out.size
    block = max(4, int(min(W, H) * BLOCKS.get(options.get("strength"), BLOCKS["medium"])))
    for r in regions:
        box = (int(r["x"] * W), int(r["y"] * H), int((r["x"] + r["w"]) * W), int((r["y"] + r["h"]) * H))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            continue
        part = out.crop(box)
        small = part.resize((max(1, part.width // block), max(1, part.height // block)), Image.Resampling.BILINEAR)
        out.paste(small.resize(part.size, Image.Resampling.NEAREST), box[:2])
    return out


def apply(img: Image.Image, options) -> Image.Image:
    return _mosaic(img, options) if options.get("mode") == "mosaic" else _watermark(img, options)


def run(ctx, inputs, options):
    src = Path(inputs[0])
    img, meta = images.open_image(src)
    result = apply(img, options)
    ext = images.output_ext(src, None)
    task = "모자이크" if options.get("mode") == "mosaic" else None
    ctx.new_output(src, ext=ext, task=task).write_bytes(images.encode(result, ext, meta, 92))
