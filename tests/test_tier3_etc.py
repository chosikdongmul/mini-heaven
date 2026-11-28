"""3차 기타 도구: 단위 변환(화면에서 바로 계산하므로 여기서는 단위 표와 문구가 맞는지 본다. 실제 계산은 e2e)."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNITS = ROOT / "ui" / "src" / "tools" / "unit_convert" / "units.ts"
KO = json.loads((ROOT / "ui" / "src" / "i18n" / "ko.json").read_text(encoding="utf-8"))


def test_every_unit_has_korean_name():
    text = UNITS.read_text(encoding="utf-8")
    cats = re.findall(r'^\s+id: "(\w+)", //', text, re.M)
    units = re.findall(r'\{ id: "(\w+)", factor:', text)
    assert len(cats) == 8 and len(units) >= 50
    for c in cats:
        assert f"unitcat.{c}" in KO and f"unitnote.{c}" in KO, c
    for u in units:
        assert f"unit.{u}" in KO, u
    assert len(units) == len(set(units)), "단위 id가 겹치면 이름이 섞인다"


# ---------- 인코딩 고치기 ----------

import pytest  # noqa: E402

from app.api import Api  # noqa: E402
from app.core import textenc  # noqa: E402

CSV = "이름,나이,주소\r\n홍길동,32,서울시 강남구\r\n김영희,28,부산 해운대구\r\n"


def _win1252(data: bytes) -> str:
    """윈도우 프로그램이 UTF-8 글을 CP1252로 잘못 읽은 모습(없는 바이트는 제어 문자로)"""
    return "".join(chr(b) if b in (0x81, 0x8D, 0x8F, 0x90, 0x9D) else bytes([b]).decode("cp1252") for b in data)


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


@pytest.mark.parametrize(("name", "data", "encoding", "repaired"), [
    ("엑셀 저장 CP949.csv", CSV.encode("cp949"), "cp949", None),
    ("BOM 없는 UTF-8.csv", CSV.encode("utf-8"), "utf-8", None),
    ("메모장 유니코드.txt", CSV.encode("utf-16"), "utf-16", None),
    ("깨진 채 저장 1.csv", _win1252(CSV.encode("utf-8")).encode("utf-8"), "utf-8", "cp1252>utf-8"),
    ("깨진 채 저장 2.csv", CSV.encode("cp949").decode("latin-1").encode("utf-8"), "utf-8", "latin-1>cp949"),
])
def test_fix_to_excel_utf8(api, tmp_path, name, data, encoding, repaired):
    src = tmp_path / name
    src.write_bytes(data)
    preview = api.encoding_preview(str(src))
    assert preview["encoding"] == textenc.LABELS[encoding] and preview["repaired"] == bool(repaired)
    assert preview["lines"][1] == "홍길동,32,서울시 강남구"
    [job] = run(api, "text_encoding", [src], {"target": "utf8_bom"})
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert out.name == f"{src.stem}_인코딩.{src.suffix[1:]}"
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw[3:].decode("utf-8") == CSV  # 줄 바꿈(\r\n)도 그대로
    assert job["note"]["code"] == ("encoding_repaired" if repaired else "encoding_changed")
    assert src.read_bytes() == data  # 원본은 그대로


def test_plain_korean_is_never_touched():
    """멀쩡한 글을 '깨졌다'고 잘못 고치면 안 된다."""
    for text in ["안녕하세요. 오늘 날씨가 좋네요.", "Café résumé naïve 그리고 한글", "漢字와 한글이 섞인 文章입니다", "똠방각하 뷁 쀍 햏", "ì 하나만 있는 글"]:
        assert textenc.repair(text) is None, text


def test_to_cp949_and_errors(api, tmp_path):
    src = tmp_path / "자막.srt"
    src.write_bytes("1\n00:00:01,000 --> 00:00:02,000\n안녕하세요\n".encode("utf-8"))  # 줄 바꿈 \n 그대로
    [job] = run(api, "text_encoding", [src], {"target": "cp949"})
    assert Path(job["outputs"][0]).read_bytes().decode("cp949").endswith("안녕하세요\n")

    emoji = tmp_path / "이모지.txt"
    emoji.write_text("좋아요 😀 👍", encoding="utf-8")
    [job] = run(api, "text_encoding", [emoji], {"target": "cp949"})
    assert job["error"]["code"] == "cp949_unsupported" and "😀" in job["error"]["params"]["chars"]

    already = tmp_path / "이미.csv"
    already.write_bytes(b"\xef\xbb\xbf" + "가,나".encode())
    [job] = run(api, "text_encoding", [already], {"target": "utf8_bom"})
    assert job["error"]["code"] == "same_encoding"

    english = tmp_path / "english.txt"
    english.write_text("hello", encoding="ascii")
    [job] = run(api, "text_encoding", [english], {"target": "cp949"})
    assert job["error"]["code"] == "same_encoding"
    [job] = run(api, "text_encoding", [english], {"target": "utf8_bom"})
    assert job["state"] == "done"

    binary = tmp_path / "사진.txt"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4)
    [job] = run(api, "text_encoding", [binary], {"target": "utf8"})
    assert job["error"]["code"] in ("not_text", "unknown_encoding")
    assert api.encoding_preview(str(binary))["error"] in ("not_text", "unknown_encoding")


def test_partial_read_keeps_utf8():
    """글자 수 세기는 앞 5MB만 읽는다. 마지막 글자가 반쯤 잘려도 CP949로 잘못 읽지 않는다."""
    data = ("가" * 10).encode("utf-8")[:-1]
    d = textenc.read(data)
    assert d.encoding == "utf-8" and d.text == "가" * 9
