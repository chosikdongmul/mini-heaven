"""앱 아이콘(packaging/icon.ico)을 캐릭터 얼굴 그림(assets/character/face.svg|png)으로 만든다.

    python scripts/make_icon.py

외주 그림으로 바꾸면 다시 실행한다. SVG는 PyMuPDF로 그림으로 바꾼다.
"""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SIZES = [16, 24, 32, 48, 64, 128, 256]


def face_image(size: int = 512) -> Image.Image:
    svg = ROOT / "assets" / "character" / "face.svg"
    if svg.is_file():
        with pymupdf.open(stream=svg.read_bytes(), filetype="svg") as doc:
            page = doc[0]
            zoom = size / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=True)
            return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")
    for name in ("face@2x.png", "face.png"):
        if (ROOT / "assets" / "character" / name).is_file():
            return Image.open(ROOT / "assets" / "character" / name).convert("RGBA")
    raise SystemExit("assets/character/face.svg 또는 face.png 가 없어요")


def main() -> None:
    img = face_image()
    square = Image.new("RGBA", (max(img.size),) * 2, (0, 0, 0, 0))
    square.paste(img, ((square.width - img.width) // 2, (square.height - img.height) // 2))
    out = ROOT / "packaging" / "icon.ico"
    square.save(out, sizes=[(s, s) for s in SIZES])
    square.resize((256, 256), Image.Resampling.LANCZOS).save(ROOT / "packaging" / "icon-256.png")
    print(out, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
