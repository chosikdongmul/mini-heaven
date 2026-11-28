"""화면 캡처 저장: 꾸민 그림(화면에서 만든 PNG)이 있으면 그것을, 없으면 찍은 그대로를 '사진' 폴더에 저장한다."""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path

from PIL import Image

from app.core import capture, paths
from app.core.jobs import ToolError


def _load(options) -> Image.Image:
    data = options.get("image") or ""
    if data.startswith("data:image/"):
        return Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1]))).convert("RGB")
    shot = Path(options.get("shot") or "")
    allowed = [(paths.data_dir() / "captures").resolve(), capture.history_dir().resolve()]
    if shot.is_file() and any(a in shot.resolve().parents for a in allowed):  # 앱이 찍은 것만
        return Image.open(shot).convert("RGB")
    raise ToolError("no_capture")


def run(ctx, inputs, options):
    img = _load(options)
    folder = ctx.new_output_dir(kind="pictures")
    name = f"캡처 {datetime.now():%Y-%m-%d %H-%M-%S}.png"
    img.save(folder / name, "PNG", optimize=True)
    if options.get("copy", True) and not capture.copy_to_clipboard(img):
        ctx.note("clipboard_busy")
