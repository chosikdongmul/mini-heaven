"""5단계 파일 정리 2차 도구: 압축·해제(ZIP·7Z·ALZ, 암호, 나눠 담기, 한글 이름), 사진 날짜별 정리."""

from __future__ import annotations

import os
import shutil
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines

ARCH = Path(__file__).parent / "fixtures" / "archives"
IMAGES = Path(__file__).parent / "fixtures" / "images"
need_7z = pytest.mark.skipif(engines.find("7zip") is None, reason="7-Zip 없음")


@pytest.fixture
def api():
    return Api()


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
def stuff(workdir):
    (workdir / "가족 사진").mkdir()
    (workdir / "가족 사진" / "바다 🌊.txt").write_text("파도 소리", encoding="utf-8")
    (workdir / "가족 사진" / "산").mkdir()
    (workdir / "가족 사진" / "산" / "정상.txt").write_text("야호", encoding="utf-8")
    (workdir / "메모.txt").write_text("장보기 목록", encoding="utf-8")
    return workdir


def tree(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)).replace("\\", "/"): p.read_text(encoding="utf-8")
            for p in sorted(folder.rglob("*")) if p.is_file()}


# ---------- 압축 ----------

@need_7z
def test_zip_roundtrip_keeps_korean_names(api, stuff):
    [archive] = ok(api, "file_archive", [stuff / "가족 사진", stuff / "메모.txt"], {"mode": "compress", "format": "zip"})
    assert archive.name == "가족 사진_압축.zip"
    with zipfile.ZipFile(archive) as z:  # UTF-8 표시가 있어 어디서나 이름이 바로 보임
        names = {i.filename: bool(i.flag_bits & 0x800) for i in z.infolist()}
    assert "가족 사진/바다 🌊.txt" in names and names["메모.txt"] is False or names["가족 사진/바다 🌊.txt"]
    shutil.rmtree(stuff / "가족 사진")
    ok(api, "file_archive", [archive], {"mode": "auto"})
    assert tree(stuff / "가족 사진_압축") == {"가족 사진/바다 🌊.txt": "파도 소리", "가족 사진/산/정상.txt": "야호", "메모.txt": "장보기 목록"}


@need_7z
def test_7z_password(api, stuff):
    [archive] = ok(api, "file_archive", [stuff / "메모.txt"], {"mode": "compress", "format": "7z", "password": "가족1234"})
    assert archive.suffix == ".7z"
    assert failed(api, "file_archive", [archive], {"mode": "extract"}) == "need_password"
    assert failed(api, "file_archive", [archive], {"mode": "extract", "password": "틀림"}) == "wrong_password"
    [out] = ok(api, "file_archive", [archive], {"mode": "extract", "password": "가족1234"})
    assert out.read_text(encoding="utf-8") == "장보기 목록"


@need_7z
def test_zip_password_chars(api, stuff):
    """화면에서 거르는 글자의 안전망: 7-Zip의 ZIP은 한글 암호에서 '매개 변수가 틀립니다'로 멈추고, 큰따옴표는 풀 때 깨진다.
    기호·공백은 된다."""
    for bad in ("가족1234", 'fam"ily'):
        assert failed(api, "file_archive", [stuff / "메모.txt"], {"mode": "compress", "format": "zip", "password": bad}) == "password_chars"
    pw = r"Fam 1!#$%&'()*+,-./:;<=>?@[\]^_`{|}~"
    [archive] = ok(api, "file_archive", [stuff / "메모.txt"], {"mode": "compress", "format": "zip", "password": pw})
    assert failed(api, "file_archive", [archive], {"mode": "extract", "password": "wrong"}) == "wrong_password"
    [out] = ok(api, "file_archive", [archive], {"mode": "extract", "password": pw})
    assert out.read_text(encoding="utf-8") == "장보기 목록"


@need_7z
def test_split_volumes(api, workdir):
    big = workdir / "큰 파일.bin"
    big.write_bytes(os.urandom(30 * 1024 * 1024))
    parts = ok(api, "file_archive", [big], {"mode": "compress", "format": "zip", "split": "25m"})
    assert sorted(p.name for p in parts) == ["큰 파일_압축.zip.001", "큰 파일_압축.zip.002"]
    big.rename(workdir / "원본.bin")
    [out] = ok(api, "file_archive", [workdir / "큰 파일_압축.zip.001"], {"mode": "extract"})
    assert out.read_bytes() == (workdir / "원본.bin").read_bytes()


@need_7z
def test_old_cp949_zip(api, workdir):
    """옛 윈도우 ZIP: 이름이 CP949이고 UTF-8 표시가 없다."""
    path = workdir / "옛날 압축.zip"
    korean = "한글문서.txt".encode("cp949")
    placeholder = b"X" * (len(korean) - 4) + b".txt"  # 영문으로 만든 뒤 이름 바이트만 CP949로 바꿔 넣는다
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(placeholder.decode("ascii"), "내용")
    path.write_bytes(path.read_bytes().replace(placeholder, korean))
    with zipfile.ZipFile(path) as z:
        assert not z.infolist()[0].flag_bits & 0x800  # UTF-8 표시 없음
    [out] = ok(api, "file_archive", [path], {"mode": "extract"})
    assert out.name == "한글문서.txt"


# ---------- 알집 ----------

@pytest.fixture
def alzs(workdir):
    for f in ARCH.glob("*.a*"):
        shutil.copy2(f, workdir / f.name)
    return workdir


@pytest.mark.parametrize("name,password,expect", [
    ("deflate_pure.alz", "", {"text.txt": (9000, 0x1859C604)}),
    ("enc_deflate.alz", "test1234", {"a.txt": (3150, 0x7A553A9D), "b.bin": (512, 0x7735137B)}),
    ("split_store.alz", "", {"part0.bin": (40000, 0xCEE0AFEE), "part3.bin": (40000, 0xD0333732)}),
    ("dir_tree.alz", "", {"work/tree/top.txt": (10, None)}),
])
def test_alz(api, alzs, name, password, expect):
    outs = ok(api, "file_archive", [alzs / name], {"mode": "extract", "password": password})
    root = outs[0].parents[len(Path(name).stem.split("/")) - 1]
    got = {}
    for p in outs:
        rel = str(p.relative_to(alzs / Path(name).stem)).replace("\\", "/")
        got[rel] = (p.stat().st_size, zlib.crc32(p.read_bytes()) & 0xFFFFFFFF)
    for rel, (size, crc) in expect.items():
        assert got[rel][0] == size and (crc is None or got[rel][1] == crc), rel
    assert root.exists()


def test_alz_errors(api, alzs, workdir):
    assert failed(api, "file_archive", [alzs / "enc_store.alz"], {"mode": "extract", "password": "nope"}) == "wrong_password"
    assert failed(api, "file_archive", [alzs / "bzip2.alz"], {"mode": "extract"}) == "alz_bzip2"
    egg = workdir / "반디집.egg"
    egg.write_bytes(b"EGGA")
    assert failed(api, "file_archive", [egg], {"mode": "extract"}) == "egg_unsupported"


# ---------- 사진 날짜별 정리 ----------

@pytest.fixture
def album(workdir):
    folder = workdir / "휴대폰 사진"
    folder.mkdir()
    for f in IMAGES.glob("*.heic"):
        shutil.copy2(f, folder / f.name)  # 찍은 날: 2023-02-21, 2018-07-31
    no_exif = folder / "스크린샷.png"
    no_exif.write_bytes(b"\x89PNG\r\n\x1a\n")
    ts = datetime(2025, 12, 24, 9).timestamp()
    os.utime(no_exif, (ts, ts))
    (folder / "메모.txt").write_text("사진 아님", encoding="utf-8")
    return folder


def test_organize_preview_and_copy(api, album):
    preview = api.organize_preview(str(album), {"action": "copy"})
    assert preview["total"] == 3
    assert preview["folders"] == [{"folder": "2018 / 2018-07", "count": 1}, {"folder": "2023 / 2023-02", "count": 1},
                                  {"folder": "2025 / 2025-12", "count": 1}]
    outs = ok(api, "photo_organize", [album], {"action": "copy"})
    root = album.with_name("휴대폰 사진_날짜별")
    assert {str(p.relative_to(root)).replace("\\", "/") for p in outs} == {
        "2023/2023-02/아이폰 사진.heic", "2018/2018-07/아이폰 세로 사진.heic", "2025/2025-12/스크린샷.png"}
    assert len(list(album.iterdir())) == 4  # 원본은 그대로


def test_organize_move_and_undo(api, album):
    before = sorted(p.name for p in album.iterdir())
    ok(api, "photo_organize", [album], {"action": "move", "layout": "month"})
    assert sorted(p.name for p in album.iterdir()) == ["2018-07", "2023-02", "2025-12", "메모.txt"]
    assert api.organize_undo() == {"ok": True, "restored": 3, "skipped": 0}
    assert sorted(p.name for p in album.iterdir()) == before  # 빈 폴더도 정리됨


def test_organize_nothing(api, workdir):
    empty = workdir / "빈 폴더"
    empty.mkdir()
    assert failed(api, "photo_organize", [empty]) == "no_photos"
