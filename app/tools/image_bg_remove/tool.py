"""배경 지우기: IS-Net(DIS) 모델을 onnxruntime으로 돌려 사람·물건의 윤곽(마스크)을 얻는다. 인터넷을 쓰지 않는다."""

from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from app.core import engines, images

SIZE = 1024
FILL = {"white": (255, 255, 255), "black": (0, 0, 0), "blue": (214, 234, 248)}
_session = None
_lock = threading.Lock()


def _model():
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
            path = engines.require("model_isnet")
            _session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        return _session


def mask_of(img: Image.Image) -> Image.Image:
    """0~255 마스크(255 = 남길 부분)."""
    session = _model()
    x = np.asarray(img.convert("RGB").resize((SIZE, SIZE), Image.Resampling.BILINEAR), dtype=np.float32)
    x = x / max(float(x.max()), 1e-6) - 0.5  # rembg와 같은 정규화(평균 0.5, 표준편차 1)
    x = x.transpose(2, 0, 1)[None]
    out = session.run(None, {session.get_inputs()[0].name: x})[0][0][0]
    out = (out - out.min()) / max(float(out.max() - out.min()), 1e-8)
    return Image.fromarray((out * 255).astype(np.uint8)).resize(img.size, Image.Resampling.BILINEAR)


def apply(img: Image.Image, options) -> Image.Image:
    rgba = img.convert("RGBA")
    rgba.putalpha(mask_of(img))
    fill = FILL.get(options.get("background", "transparent"))
    if fill is None:
        return rgba
    bg = Image.new("RGBA", rgba.size, fill + (255,))
    return Image.alpha_composite(bg, rgba).convert("RGB")


def run(ctx, inputs, options):
    src = Path(inputs[0])
    img, meta = images.open_image(src)
    ctx.progress(0.1, "bg_thinking")
    result = apply(img, options)
    transparent = options.get("background", "transparent") == "transparent"
    ext = ".png" if transparent else ".jpg"
    meta.pop("exif", None) if transparent else None
    ctx.new_output(src, ext=ext).write_bytes(images.encode(result, ext, meta, 92))
