"""캐릭터 그림: 6장이 다 있고, SVG/PNG 어느 쪽으로 바꿔 넣어도 읽힌다."""

import base64
import xml.etree.ElementTree as ET

from app.core import assets, paths

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def test_six_temp_svgs_exist_and_parse():
    for name in assets.CHARACTER_NAMES:
        file = paths.CHARACTER_DIR / f"{name}.svg"
        root = ET.parse(file).getroot()
        assert root.tag.endswith("svg")
        assert root.get("viewBox")


def test_svg_preferred(tmp_path):
    (tmp_path / "done.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (tmp_path / "done.png").write_bytes(PNG_1PX)
    assert assets.character("done", tmp_path)["src"].startswith("data:image/svg+xml;base64,")


def test_png_with_2x(tmp_path):
    (tmp_path / "done.png").write_bytes(PNG_1PX)
    (tmp_path / "done@2x.png").write_bytes(PNG_1PX)
    img = assets.character("done", tmp_path)
    assert img["src"].startswith("data:image/png;base64,")
    assert img["src2x"].startswith("data:image/png;base64,")


def test_only_2x_png(tmp_path):
    (tmp_path / "fail@2x.png").write_bytes(PNG_1PX)
    assert assets.character("fail", tmp_path)["src"].startswith("data:image/png")


def test_missing_is_none(tmp_path):
    assert assets.character("idle", tmp_path) is None
