"""개인정보 지우기: GPS(찍은 장소)만, 또는 모든 촬영 정보(EXIF·XMP·IPTC·설명)를 뺀다.

JPG는 압축된 그림 자료는 그대로 두고 정보 덩어리(세그먼트)만 바꿔 화질 손실이 없다.
다른 형식은 그림을 다시 저장한다(HEIC는 JPG로).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.core import images
from app.core.jobs import ToolError

GPS_IFD = 0x8825
SOS, APP1, APP13, COM = 0xDA, 0xE1, 0xED, 0xFE


def _segments(data: bytes):
    """JPEG 머리 부분의 (표시, 덩어리 전체) 목록과 그림 자료가 시작하는 위치."""
    if data[:2] != b"\xff\xd8":
        raise ToolError("not_image", "jpeg", name="")
    i, out = 2, []
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ToolError("not_image", "broken jpeg", name="")
        marker = data[i + 1]
        if marker == SOS:
            return out, i
        length = int.from_bytes(data[i + 2:i + 4], "big")
        out.append((marker, data[i:i + 2 + length]))
        i += 2 + length
    raise ToolError("not_image", "no image data", name="")


def strip_jpeg(data: bytes, keep_except_gps: bool) -> bytes:
    """keep_except_gps=True: EXIF는 두고 GPS만 뺌. False: EXIF·XMP·IPTC·설명 모두 뺌(색 정보 ICC는 유지)."""
    segs, body = _segments(data)
    out = bytearray(b"\xff\xd8")
    for marker, seg in segs:
        payload = seg[4:]
        is_exif = marker == APP1 and payload.startswith(b"Exif\x00\x00")
        is_xmp = marker == APP1 and payload.startswith(b"http://ns.adobe.com/xap/")
        if is_exif and keep_except_gps:
            exif = Image.Exif()
            exif.load(payload)
            exif.pop(GPS_IFD, None)
            new = exif.tobytes()  # "Exif\0\0" + TIFF
            out += b"\xff\xe1" + (len(new) + 2).to_bytes(2, "big") + new
            continue
        if is_exif or is_xmp or (not keep_except_gps and marker in (APP13, COM)):
            continue  # XMP에는 장소가 따로 들어 있을 수 있어서 위치만 지울 때도 뺀다
        out += seg
    return bytes(out + data[body:])


def run(ctx, inputs, options):
    src = Path(inputs[0])
    location_only = options.get("what", "location") == "location"
    if src.suffix.lower() in (".jpg", ".jpeg"):
        data = strip_jpeg(src.read_bytes(), keep_except_gps=location_only)
        ctx.new_output(src).write_bytes(data)
        return
    img, meta = images.open_image(src)
    ext = images.output_ext(src, None)
    if location_only and meta.get("exif"):
        exif = Image.Exif()
        exif.load(meta["exif"])
        exif.pop(GPS_IFD, None)
        meta["exif"] = exif.tobytes()
    else:
        meta.pop("exif", None)
    ctx.new_output(src, ext=ext).write_bytes(images.encode(img, ext, meta, 95))
