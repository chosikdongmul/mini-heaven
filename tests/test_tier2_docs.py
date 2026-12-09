"""5단계 문서 2차 도구: PDF 압축, 이미지 → PDF, 서명·도장·암호."""

from __future__ import annotations

import base64
import io
import shutil
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw

from app.api import Api
from app.core import engines

DOCS = Path(__file__).parent / "fixtures" / "docs"
IMAGES = Path(__file__).parent / "fixtures" / "images"


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def work(workdir):
    for f in list(DOCS.glob("*.pdf")) + list(IMAGES.glob("*.heic")):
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
def photo_pdf(work):
    """사진이 크게 들어간 PDF(압축할 여지가 큼)."""
    img = Image.open(IMAGES / "아이폰 사진.heic") if False else None  # noqa: F841
    from app.core import images

    photo, meta = images.open_image(work / "아이폰 사진.heic")
    data = images.encode(photo, ".jpg", {}, 95)
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=data)
    path = work / "사진 보고서.pdf"
    doc.save(path)
    return path


# ---------- PDF 압축 ----------

@pytest.mark.skipif(engines.find("ghostscript") is None, reason="Ghostscript 없음")
@pytest.mark.parametrize("strength", ["medium", "strong"])
def test_compress_with_ghostscript(api, photo_pdf, strength):
    [out] = ok(api, "pdf_compress", [photo_pdf], {"strength": strength})
    assert out.name == "사진 보고서_압축.pdf"
    assert out.stat().st_size < photo_pdf.stat().st_size * 0.5
    with pymupdf.open(out) as d:
        assert d.page_count == 2


def test_compress_light_or_no_gain(api, work):
    jobs = run(api, "pdf_compress", [work / "안내문 3쪽.pdf"], {"strength": "light"})
    assert jobs[0]["state"] == "done" or jobs[0]["error"]["code"] == "no_gain"


def test_compress_encrypted(api, work):
    assert failed(api, "pdf_compress", [work / "암호 걸린 안내문.pdf"]) == "encrypted"


# ---------- 이미지 → PDF ----------

def test_images_to_pdf_a4_orientation(api, work):
    land, port = work / "아이폰 사진.heic", work / "아이폰 세로 사진.heic"
    [out] = ok(api, "image_to_pdf", [port, land], {"page": "a4", "margin": "small"})
    assert out.name == "아이폰 세로 사진_PDF.pdf"  # 첫 그림 이름
    with pymupdf.open(out) as d:
        assert d.page_count == 2
        assert d[0].rect.height > d[0].rect.width  # 세로 사진 → 세로 A4
        assert d[1].rect.width > d[1].rect.height  # 가로 사진 → 가로 A4
        assert len(d[0].get_images()) == 1


def test_images_to_pdf_fit_and_transparent(api, workdir):
    png = workdir / "투명 로고.png"
    Image.new("RGBA", (300, 150), (0, 128, 255, 120)).save(png)
    [out] = ok(api, "image_to_pdf", [png], {"page": "fit"})
    with pymupdf.open(out) as d:
        assert round(d[0].rect.width) == 144 and round(d[0].rect.height) == 72  # 150dpi 기준


# ---------- 서명·도장 / PDF 암호 ----------

def signature_png() -> str:
    img = Image.new("RGBA", (200, 80), (0, 0, 0, 0))
    ImageDraw.Draw(img).line([(10, 60), (60, 10), (110, 60), (190, 20)], fill=(20, 30, 200, 255), width=8)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_sign_last_page_at_box(api, work):
    box = {"x": 0.5, "y": 0.7, "w": 0.3}
    [out] = ok(api, "pdf_sign", [work / "안내문 3쪽.pdf"], {"image": signature_png(), "box": box, "pages": "last"})
    assert out.name == "안내문 3쪽_서명.pdf"
    with pymupdf.open(out) as d:
        assert [len(p.get_image_info()) for p in d] == [0, 0, 1]  # 실제로 그려진 그림
        [info] = d[2].get_image_info()
        x0, y0, x1, _ = info["bbox"]
        assert abs(x0 - 0.5 * 595) < 2 and abs(y0 - 0.7 * 842) < 2 and abs((x1 - x0) - 0.3 * 595) < 2


def test_sign_all_pages(api, work):
    [out] = ok(api, "pdf_sign", [work / "안내문 3쪽.pdf"], {"image": signature_png(), "pages": "all"})
    with pymupdf.open(out) as d:
        assert [len(p.get_image_info()) for p in d] == [1, 1, 1]


def test_sign_needs_image(api, work):
    assert failed(api, "pdf_sign", [work / "안내문 3쪽.pdf"], {}) == "no_signature"


def test_lock_and_unlock(api, work):
    src = work / "안내문 3쪽.pdf"
    [locked] = ok(api, "pdf_lock", [src], {"mode": "lock", "password": "가족1234"})
    assert locked.name == "안내문 3쪽_암호.pdf"
    with pymupdf.open(locked) as d:
        assert d.needs_pass and not d.authenticate("틀림") and d.authenticate("가족1234")
    assert failed(api, "pdf_lock", [locked], {"mode": "unlock", "password": "틀림"}) == "wrong_password"
    [opened] = ok(api, "pdf_lock", [locked], {"mode": "unlock", "password": "가족1234"})
    with pymupdf.open(opened) as d:
        assert not d.needs_pass and "1쪽" in d[0].get_text()
    assert failed(api, "pdf_lock", [src], {"mode": "unlock", "password": "x"}) == "not_locked"
    assert failed(api, "pdf_lock", [src], {"mode": "lock", "password": "12"}) == "short_password"


def test_stamp_white_background_removed(work, tmp_path):
    from app.core import images

    stamp = tmp_path / "도장.png"
    img = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(img).ellipse((10, 10, 90, 90), outline=(200, 20, 20), width=8)
    img.save(stamp)
    url = images.as_png_data_url(stamp, remove_white=True)
    out = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
    assert out.mode == "RGBA" and out.getpixel((out.width // 2, out.height // 2))[3] == 0  # 가운데 흰 곳은 투명
    assert out.size[0] <= 86  # 빈 여백은 잘라 냄


def test_page_image_api(api, work):
    p = api.pdf_page_image(str(work / "안내문 3쪽.pdf"), "last")
    assert p["index"] == 2 and p["count"] == 3 and p["src"].startswith("data:image/png")


def test_signature_library_save_list_delete(api):
    assert api.signatures() == []
    r = api.signature_save(signature_png())
    assert r["id"]
    [item] = api.signatures()
    assert item["id"] == r["id"] and item["image"] == signature_png()
    assert api.signature_save("data:image/png;base64,bm90IGFuIGltYWdl") == {"error": "bad_image"}
    assert api.signature_save("javascript:alert(1)") == {"error": "bad_image"}
    assert api.signature_delete("../../설정") is False  # 보관함 밖은 못 지움
    assert api.signature_delete(r["id"]) is True and api.signatures() == []


def test_signature_export_png(api, tmp_path):
    """서명을 배경 없는 PNG로 내보내기(한글·워드에 그림으로 넣을 때)."""
    picked = []

    class FakeWindow:
        def create_file_dialog(self, kind, **kw):
            picked.append(kw)
            return str(tmp_path / "내 서명")  # 확장자 없이 적어도 .png 로

    api._window = FakeWindow()
    r = api.signature_export(signature_png())
    assert r == {"path": str(tmp_path / "내 서명.png")}
    assert picked[0]["save_filename"] == "서명.png"
    out = Image.open(tmp_path / "내 서명.png")
    assert out.format == "PNG" and out.mode == "RGBA" and out.getpixel((2, 2))[3] == 0  # 바탕은 투명
    assert api.signature_export("javascript:alert(1)") == {"error": "bad_image"}

    api._window = type("W", (), {"create_file_dialog": lambda self, kind, **kw: None})()
    assert api.signature_export(signature_png()) == {"error": "canceled"}


def test_name_seal_shapes():
    from app.core import signatures

    assert signatures.make_seal("  ")["error"] == "seal_empty"
    for text in ("김", "홍길", "홍길동", "남궁민수", "남궁민수다섯"):
        for shape in ("circle", "square"):
            url = signatures.make_seal(text, shape)["image"]
            img = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
            assert img.mode == "RGBA" and img.size == (400, 400)
            assert img.getpixel((5, 5))[3] == 0  # 바깥은 투명
            red = sum(1 for px in img.getdata() if px[3] > 128 and px[0] > 150 and px[1] < 80)
            assert red > 400 * 400 * 0.08  # 테두리+글자가 빨갛게 찍힘
