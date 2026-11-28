"""5단계 기타 2차 도구: QR코드 만들기·읽기, 글자 수 세기(TXT 읽기)."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.api import Api


@pytest.fixture
def api(tmp_path):
    a = Api()
    a.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    return a


def run(api, tool, inputs, options):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options)
    assert api._queue.wait_all(60)
    return [j for j in api.list_jobs() if j["id"] in {x["id"] for x in jobs}]


def _logo() -> str:
    img = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((0, 0, 79, 79), fill=(230, 60, 60, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.mark.parametrize("logo", ["", "logo"])
def test_qr_make_then_read(api, tmp_path, logo):
    text = "https://미니프로그램천국.kr/가족 모임 📍"
    [job] = run(api, "qr_code", [], {"mode": "make", "text": text, "size": "600", "logo": _logo() if logo else ""})
    assert job["state"] == "done", job["error"]
    png = Path(job["outputs"][0])
    assert png.parent == tmp_path / "결과" and png.name.startswith("QR ")
    with Image.open(png) as im:
        assert im.size == (600, 600)
    assert api.qr_read(str(png)) == [text]  # 로고로 가운데를 가려도 읽힘
    [read] = run(api, "qr_code", [png], {"mode": "read"})
    assert read["state"] == "done" and read["note"]["params"]["text"] == text
    assert Path(read["outputs"][0]).read_text(encoding="utf-8-sig") == text


def test_qr_errors(api, tmp_path):
    [job] = run(api, "qr_code", [], {"mode": "make", "text": "  "})
    assert job["error"]["code"] == "no_qr_text"
    blank = tmp_path / "빈 사진.png"
    Image.new("RGB", (200, 200), "white").save(blank)
    [job] = run(api, "qr_code", [blank], {"mode": "read"})
    assert job["error"]["code"] == "no_qr_found"
    assert api.qr_preview({"text": "안녕"}).startswith("data:image/png")
    assert api.qr_preview({"text": ""}) is None


def test_read_text_encodings(api, tmp_path):
    a = tmp_path / "자소서.txt"
    a.write_bytes("안녕하세요".encode("cp949"))
    b = tmp_path / "메모.txt"
    b.write_text("반가워요 😊", encoding="utf-8-sig")
    assert api.read_text(str(a)) == "안녕하세요"
    assert api.read_text(str(b)) == "반가워요 😊"
