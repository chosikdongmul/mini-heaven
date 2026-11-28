"""QR코드 만들기(qrcode) / 읽기(OpenCV QRCodeDetector). 미리보기와 저장이 같은 함수(make_image)를 쓴다."""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path

from PIL import Image

from app.core import images
from app.core.jobs import ToolError


def make_image(options, size: int | None = None) -> Image.Image:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_M

    text = (options.get("text") or "").strip()
    if not text:
        raise ToolError("no_qr_text")
    logo = options.get("logo") or ""
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_H if logo else ERROR_CORRECT_M, border=2, box_size=10)
    qr.add_data(text)
    qr.make(fit=True)
    color = options.get("color") or "#111111"
    img = qr.make_image(fill_color=color, back_color="white").get_image().convert("RGB")
    target = int(size or options.get("size") or 600)
    img = img.resize((target, target), Image.Resampling.NEAREST)
    if logo.startswith("data:image/"):
        mark = Image.open(io.BytesIO(base64.b64decode(logo.split(",", 1)[1]))).convert("RGBA")
        side = target // 5  # 오류 복원(H)이 가려진 30%까지 버티므로 가운데 20%는 안전
        mark.thumbnail((side, side), Image.Resampling.LANCZOS)
        pad = Image.new("RGBA", (mark.width + 12, mark.height + 12), (255, 255, 255, 255))
        pad.alpha_composite(mark, (6, 6))
        img.paste(pad, ((target - pad.width) // 2, (target - pad.height) // 2), pad)
    return img


def read_image(path: str | Path) -> list[str]:
    import cv2
    import numpy as np

    img, _ = images.open_image(path)
    arr = np.array(img.convert("RGB"))[:, :, ::-1]
    detector = cv2.QRCodeDetector()
    ok, texts, _, _ = detector.detectAndDecodeMulti(arr)
    found = [t for t in (texts if ok else []) if t]
    if not found:
        text = detector.detectAndDecode(arr)[0]
        found = [text] if text else []
    return found


def run(ctx, inputs, options):
    if options.get("mode") == "read":
        if not inputs:
            raise ToolError("need_input_image")
        src = Path(inputs[0])
        found = read_image(src)
        if not found:
            raise ToolError("no_qr_found", "", name=src.name)
        ctx.new_output(src, ext=".txt").write_text("\n".join(found), encoding="utf-8-sig")
        ctx.note("qr_found", text=" / ".join(found)[:300])
        return
    img = make_image(options)
    folder = ctx.new_output_dir(kind="pictures")
    img.save(folder / f"QR {datetime.now():%Y-%m-%d %H-%M-%S}.png", "PNG")
