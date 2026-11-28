"""용량·크기 줄이기: 긴 변 / 비율 / 목표 용량. 원본보다 크게 키우지는 않는다."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.core import images
from app.core.jobs import ToolError


def _scaled(img: Image.Image, factor: float) -> Image.Image:
    if factor >= 1:
        return img
    size = (max(1, round(img.width * factor)), max(1, round(img.height * factor)))
    return img.resize(size, Image.Resampling.LANCZOS)


def _to_target(ctx, img, meta, ext: str, target: int) -> bytes:
    """목표 용량 이하가 될 때까지: 품질을 먼저 낮추고(JPG·WEBP), 그래도 크면 크기를 줄인다."""
    lossy = ext in (".jpg", ".jpeg", ".webp")
    scale, best = 1.0, None
    for step in range(12):
        ctx.check_cancel()
        ctx.progress(0.1 + 0.07 * step)
        candidate = _scaled(img, scale)
        if lossy:
            lo, hi, found = 40, 92, None
            while lo <= hi:  # 목표 안에서 가장 높은 품질
                q = (lo + hi) // 2
                data = images.encode(candidate, ext, meta, q)
                if len(data) <= target:
                    found, lo = data, q + 1
                else:
                    hi = q - 1
            if found:
                return found
            best = images.encode(candidate, ext, meta, 40)
        else:
            best = images.encode(candidate, ext, meta)
            if len(best) <= target:
                return best
        scale *= 0.8
    raise ToolError("too_small_target", "", kb=target // 1024)


def run(ctx, inputs, options):
    src = Path(inputs[0])
    ext = images.output_ext(src, options.get("format"))
    img, meta = images.open_image(src)
    mode = options.get("mode", "long")
    if mode == "target":
        data = _to_target(ctx, img, meta, ext, int(options.get("target_kb") or 500) * 1024)
    else:
        if mode == "percent":
            factor = float(options.get("percent") or 50) / 100
        else:
            factor = float(options.get("long_side") or 1920) / max(img.width, img.height)
        data = images.encode(_scaled(img, factor), ext, meta, 88)
    ctx.new_output(src, ext=ext).write_bytes(data)
