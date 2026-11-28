"""이미지 → PDF: 넣은 순서대로 한 쪽에 한 장. A4는 사진 방향(가로·세로)에 맞춰 용지를 돌린다."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.core import images

A4 = (595.28, 841.89)  # pt
MARGIN_MM = {"none": 0, "small": 8, "normal": 18}
MM = 72 / 25.4


def run(ctx, inputs, options):
    sources = [Path(p) for p in inputs]
    doc = pymupdf.open()
    for i, src in enumerate(sources):
        ctx.progress(i / len(sources))
        img, meta = images.open_image(src)
        has_alpha = "A" in img.getbands()
        data = images.encode(img, ".png" if has_alpha else ".jpg", {"icc_profile": meta.get("icc_profile")}, 92)
        w, h = img.size
        if options.get("page", "a4") == "fit":
            # 사진 크기 그대로(150dpi 기준으로 쪽 크기를 정한다)
            page = doc.new_page(width=w * 72 / 150, height=h * 72 / 150)
            rect = page.rect
        else:
            pw, ph = A4 if h >= w else A4[::-1]
            page = doc.new_page(width=pw, height=ph)
            m = MARGIN_MM.get(options.get("margin", "small"), 8) * MM
            rect = pymupdf.Rect(m, m, pw - m, ph - m)
        page.insert_image(rect, stream=data, keep_proportion=True)
    out = ctx.new_output(sources[0], ext=".pdf")
    doc.save(out, garbage=3, deflate=True)
    doc.close()
