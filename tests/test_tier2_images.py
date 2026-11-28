"""5단계 이미지 2차 도구: 개인정보 지우기, 워터마크·모자이크, 배경 지우기(AI)."""

from __future__ import annotations

import base64
import io
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.api import Api
from app.core import engines

IMAGES = Path(__file__).parent / "fixtures" / "images"
GPS = 0x8825


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def photos(workdir):
    for f in IMAGES.glob("*.heic"):
        shutil.copy2(f, workdir / f.name)
    return workdir


def run(api, tool, inputs, options=None):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(300)
    ids = {j["id"] for j in jobs}
    return [j for j in api.list_jobs() if j["id"] in ids]


def ok(api, tool, inputs, options=None):
    jobs = run(api, tool, inputs, options)
    for j in jobs:
        assert j["state"] == "done", j["error"]
    return [Path(o) for j in jobs for o in j["outputs"]]


def failed(api, tool, inputs, options=None):
    [job] = run(api, tool, inputs, options)
    assert job["state"] == "failed", job
    return job["error"]["code"]


@pytest.fixture
def gps_jpg(workdir):
    """찍은 장소(GPS)·기종·XMP가 든 JPG."""
    img = Image.new("RGB", (64, 48), (120, 160, 200))
    exif = img.getexif()
    exif[0x0110] = "Galaxy S26"  # EXIF 글자 칸은 영문(ASCII)만
    exif[0x0132] = "2026:05:05 10:00:00"
    gps = exif.get_ifd(GPS)
    gps[1], gps[2], gps[3], gps[4] = "N", (37.0, 33.0, 0.0), "E", (126.0, 58.0, 0.0)
    path = workdir / "제주 여행.jpg"
    img.save(path, exif=exif.tobytes(), quality=90,
             xmp=b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><exif:GPSLatitude>37,33N</exif:GPSLatitude></x:xmpmeta>')
    return path


# ---------- 개인정보 지우기 ----------

def _jpeg_body(data: bytes) -> bytes:
    """그림 자료(SOS 이후) — 정보만 바꾸면 이 부분은 똑같아야 한다."""
    return data[data.index(b"\xff\xda"):]


def test_privacy_location_only_lossless(api, gps_jpg):
    [out] = ok(api, "image_privacy", [gps_jpg], {"what": "location"})
    assert out.name == "제주 여행_정보삭제.jpg"
    with Image.open(out) as im:
        exif = im.getexif()
        assert not exif.get_ifd(GPS)  # 장소는 빠지고
        assert exif.get(0x0110) == "Galaxy S26"  # 기종은 남는다
        assert "xmp" not in im.info
    assert _jpeg_body(out.read_bytes()) == _jpeg_body(gps_jpg.read_bytes())  # 화질 손실 없음


def test_privacy_all(api, gps_jpg):
    [out] = ok(api, "image_privacy", [gps_jpg], {"what": "all"})
    with Image.open(out) as im:
        assert len(im.getexif()) == 0
    assert _jpeg_body(out.read_bytes()) == _jpeg_body(gps_jpg.read_bytes())


def test_privacy_heic_becomes_jpg(api, photos):
    [out] = ok(api, "image_privacy", [photos / "아이폰 사진.heic"], {"what": "all"})
    assert out.suffix == ".jpg"
    with Image.open(out) as im:
        assert im.getexif().get(272) is None


# ---------- 워터마크·모자이크 ----------

def _logo() -> str:
    img = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((5, 5, 55, 55), fill=(230, 40, 40, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.fixture
def plain(workdir):
    path = workdir / "하늘 사진.png"
    Image.new("RGB", (800, 600), (40, 90, 160)).save(path)
    return path


def changed_box(a: Path, b: Path):
    from PIL import ImageChops

    with Image.open(a) as x, Image.open(b) as y:
        return ImageChops.difference(x.convert("RGB"), y.convert("RGB")).getbbox()


def test_watermark_text_bottom_right(api, plain):
    [out] = ok(api, "image_watermark", [plain], {"mode": "watermark", "text": "우리 가족 ©", "position": "br"})
    assert out.name == "하늘 사진_워터마크.png"
    box = changed_box(plain, out)
    assert box and box[0] > 400 and box[1] > 450  # 오른쪽 아래만 바뀜


def test_watermark_logo_and_tile(api, plain):
    [out] = ok(api, "image_watermark", [plain], {"mode": "watermark", "logo": _logo(), "position": "tile", "opacity": 100})
    box = changed_box(plain, out)
    assert box[2] - box[0] > 600 and box[3] - box[1] > 400  # 바둑판으로 가득


def test_watermark_needs_content(api, plain):
    assert failed(api, "image_watermark", [plain], {"mode": "watermark"}) == "no_watermark"


def test_mosaic_only_inside_region(api, workdir):
    src = workdir / "번호판.png"
    img = Image.new("RGB", (400, 300), "white")
    draw = ImageDraw.Draw(img)
    for x in range(0, 400, 6):
        draw.line([(x, 0), (x, 300)], fill="black", width=2)
    img.save(src)
    region = {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}
    [out] = ok(api, "image_watermark", [src], {"mode": "mosaic", "regions": [region], "strength": "strong"})
    assert out.name == "번호판_모자이크.png"
    box = changed_box(src, out)
    assert box[0] >= 99 and box[1] >= 74 and box[2] <= 301 and box[3] <= 226
    assert failed(api, "image_watermark", [src], {"mode": "mosaic"}) == "no_regions"


def test_preview_api_matches_tool(api, plain):
    p = api.image_preview("image_watermark", str(plain), {"mode": "watermark", "text": "미리보기"})
    assert p["src"].startswith("data:image/") and (p["width"], p["height"]) == (800, 600)


# ---------- 배경 지우기 ----------

@pytest.mark.skipif(engines.find("model_isnet") is None, reason="배경 지우기 모델 없음(엔진 받기)")
def test_background_removal(api, photos):
    [png] = ok(api, "image_bg_remove", [photos / "아이폰 사진.heic"], {"background": "transparent"})
    with Image.open(png) as im:
        assert im.mode == "RGBA" and im.size == (4032, 3024)
        alpha = im.getchannel("A").resize((40, 30))
        values = list(alpha.get_flattened_data()) if hasattr(alpha, "get_flattened_data") else list(alpha.getdata())
        clear = sum(v < 20 for v in values) / len(values)
        assert 0.5 < clear < 0.95  # 배경은 투명, 강아지는 남음
    [jpg] = ok(api, "image_bg_remove", [photos / "아이폰 사진.heic"], {"background": "white"})
    with Image.open(jpg) as im:
        assert im.format == "JPEG" and im.getpixel((10, 10))[0] > 240


def test_models_status(api):
    status = {m["id"]: m for m in api.models_status()}
    assert status["model_isnet"]["size_mb"] > 100
