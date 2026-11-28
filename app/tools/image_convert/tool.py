"""이미지 형식 변환: HEIC·WEBP·PNG·BMP·DICOM → JPG·PNG·WEBP·DICOM. 방향을 바로잡고 색 정보(ICC)·촬영 정보(EXIF)는 그대로.
DICOM 은 밝기 창(Window)을 적용해 보기 좋은 8비트 그림으로 연다(여러 장이면 첫 장)."""

from __future__ import annotations

from pathlib import Path

from app.core import images


def run(ctx, inputs, options):
    src = Path(inputs[0])
    ext = "." + options.get("format", "jpg")
    img, meta = images.open_image(src)
    ctx.progress(0.5)
    data = images.encode(img, ext, meta, int(options.get("quality") or 90))
    ctx.new_output(src, ext=ext).write_bytes(data)
