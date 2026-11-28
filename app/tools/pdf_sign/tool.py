"""서명·도장 넣기. 서명 자리(box)는 쪽 크기에 대한 비율(x, y, w: 0~1)이라 쪽 크기가 달라도 같은 자리에 들어간다."""

from __future__ import annotations

import base64
from pathlib import Path

import pymupdf

from app.core import pdf
from app.core.jobs import ToolError


def run(ctx, inputs, options):
    src = Path(inputs[0])
    image = options.get("image") or ""
    if not image.startswith("data:image/"):
        raise ToolError("no_signature")
    data = base64.b64decode(image.split(",", 1)[1])
    pix = pymupdf.Pixmap(data)
    ratio = pix.height / max(pix.width, 1)
    box = options.get("box") or {"x": 0.62, "y": 0.82, "w": 0.24}
    with pdf.open_pdf(src) as doc:
        which = options.get("pages", "last")
        targets = range(doc.page_count) if which == "all" else [0] if which == "first" else [doc.page_count - 1]
        for i in targets:
            page = doc[i]
            # 화면에 보이는 쪽(돌려진 상태) 기준 → 원래 좌표로 바꿔 넣는다
            vw, vh = page.rect.width, page.rect.height
            w = box["w"] * vw
            rect = pymupdf.Rect(box["x"] * vw, box["y"] * vh, box["x"] * vw + w, box["y"] * vh + w * ratio)
            page.insert_image(rect * page.derotation_matrix, stream=data, keep_proportion=True, rotate=page.rotation)
        doc.save(ctx.new_output(src, ext=".pdf"), garbage=3, deflate=True)
