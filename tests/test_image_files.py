"""4단계 이미지·파일 도구.

완료 기준
- 아이폰 HEIC 사진 변환(샘플: pillow-heif 시험 사진, iPhone 13 Pro·8 Plus로 찍은 실제 HEIC, BSD-3)
- 이름 변경 미리보기와 되돌리기
"""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from app.api import Api
from app.core import rename

FIX = Path(__file__).parent / "fixtures" / "images"
IPHONE = "아이폰 사진.heic"           # iPhone 13 Pro, 4032×3024
IPHONE_PORTRAIT = "아이폰 세로 사진.heic"  # iPhone 8 Plus, 3024×4032


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def photos(workdir):
    for f in FIX.glob("*.heic"):
        shutil.copy2(f, workdir / f.name)
    return workdir


def ok(api, tool, inputs, options=None):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(120)
    ids = {j["id"] for j in jobs}
    done = [j for j in api.list_jobs() if j["id"] in ids]
    for j in done:
        assert j["state"] == "done", j["error"]
    return [Path(o) for j in done for o in j["outputs"]]


def failed(api, tool, inputs, options=None):
    api.clear_finished()
    [job] = api.run_tool(tool, [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(60)
    job = api.list_jobs()[0]
    assert job["state"] == "failed"
    return job["error"]["code"]


# ---------- 이미지 형식 변환 ----------

def test_iphone_heic_to_jpg_keeps_metadata(api, photos):
    outs = ok(api, "image_convert", [photos / IPHONE, photos / IPHONE_PORTRAIT], {"format": "jpg"})
    assert [o.name for o in outs] == ["아이폰 사진_변환.jpg", "아이폰 세로 사진_변환.jpg"]
    with Image.open(outs[0]) as im:
        assert im.format == "JPEG" and im.size == (4032, 3024)
        assert im.getexif().get(272) == "iPhone 13 Pro"  # 기종 등 촬영 정보 유지
        assert im.info.get("icc_profile")  # 아이폰의 넓은 색 영역(Display P3) 유지
    with Image.open(outs[1]) as im:
        assert im.size == (3024, 4032)


@pytest.mark.parametrize("fmt,pil", [("png", "PNG"), ("webp", "WEBP")])
def test_other_formats(api, photos, fmt, pil):
    [out] = ok(api, "image_convert", [photos / IPHONE], {"format": fmt})
    with Image.open(out) as im:
        assert im.format == pil


def test_transparent_png_to_jpg_gets_white_background(api, workdir):
    src = workdir / "투명.png"
    Image.new("RGBA", (10, 10), (255, 0, 0, 0)).save(src)
    [out] = ok(api, "image_convert", [src], {"format": "jpg"})
    with Image.open(out) as im:
        assert im.getpixel((5, 5))[0] > 240 and im.getpixel((5, 5))[1] > 240


def test_exif_orientation_is_applied(api, workdir):
    src = workdir / "돌아간 사진.jpg"
    img = Image.new("RGB", (40, 20), "white")
    exif = img.getexif()
    exif[0x0112] = 6  # 90도 돌려서 보라는 표시
    img.save(src, exif=exif.tobytes())
    [out] = ok(api, "image_convert", [src], {"format": "png"})
    with Image.open(out) as im:
        assert im.size == (20, 40)
        assert im.getexif().get(0x0112, 1) == 1


def test_not_an_image(api, workdir):
    bad = workdir / "가짜.jpg"
    bad.write_text("not an image")
    assert failed(api, "image_convert", [bad]) == "not_image"



# ---------- DICOM(의료 영상) ----------

CT = "가슴 CT 단면 🩻.dcm"  # 합성 16비트 CT, JPEG 2000 무손실 압축, 밝기 창 40/400 (scripts/make_dicom_fixture.py)


def _dicom(path: Path, arr, photometric: str = "MONOCHROME2", **extra) -> Path:
    import numpy as np
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

    arr = np.asarray(arr)
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = SecondaryCaptureImageStorage, meta.MediaStorageSOPInstanceUID
    frames = arr.shape[0] if arr.ndim == 4 or (arr.ndim == 3 and photometric != "RGB") else 1
    rows, cols = arr.shape[-3:-1] if photometric == "RGB" else arr.shape[-2:]
    ds.Rows, ds.Columns = rows, cols
    if frames > 1:
        ds.NumberOfFrames = frames
    bits = arr.dtype.itemsize * 8
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = bits, bits, bits - 1, 0
    ds.PhotometricInterpretation = photometric
    ds.SamplesPerPixel = 3 if photometric == "RGB" else 1
    if photometric == "RGB":
        ds.PlanarConfiguration = 0
    for k, v in extra.items():
        setattr(ds, k, v)
    ds.PixelData = arr.tobytes()
    ds.save_as(path, enforce_file_format=True)
    return path


def test_dicom_ct_with_window_to_png(api, workdir):
    import numpy as np

    src = workdir / CT
    shutil.copy2(FIX / CT, src)
    [out] = ok(api, "image_convert", [src], {"format": "png"})
    assert out.name == "가슴 CT 단면 🩻_변환.png"
    with Image.open(out) as im:
        assert im.mode == "L" and im.size == (128, 128)
        a = np.asarray(im)
    assert a[2, 2] == 0  # 공기(-1000 HU)는 창(40±200) 밖이라 검정
    assert a[64, 64] in range(120, 140)  # 연부 조직(40 HU)은 창 가운데라 회색
    assert a[64, 64 + 53] == 255  # 뼈(900 HU)는 흰색


def test_dicom_variants(api, workdir):
    import numpy as np

    ramp = np.tile(np.arange(0, 4096, 64, dtype=np.uint16), (32, 1))  # 창 정보 없는 12비트 → 펴서 0~255
    mono1 = _dicom(workdir / "반전.dcm", ramp, "MONOCHROME1")
    frames = _dicom(workdir / "여러 장.dcm", np.stack([np.full((20, 30), 10, np.uint8), np.full((20, 30), 200, np.uint8)]))
    rgb = _dicom(workdir / "컬러 초음파.dcm", np.dstack([np.full((16, 16), 200, np.uint8), np.zeros((16, 16), np.uint8),
                                                      np.full((16, 16), 50, np.uint8)]), "RGB")
    no_ext = workdir / "확장자없음"
    shutil.copy2(rgb, no_ext)  # 머리말(DICM)로도 알아본다
    outs = ok(api, "image_convert", [mono1, frames, rgb], {"format": "png"})
    with Image.open(outs[0]) as im:
        a = np.asarray(im)
        assert a[0, 0] == 255 and a[0, -1] == 0  # MONOCHROME1: 작은 값이 밝음
    with Image.open(outs[1]) as im:
        assert im.size == (30, 20)  # 여러 장이면 첫 장
    with Image.open(outs[2]) as im:
        assert im.mode == "RGB" and im.getpixel((5, 5)) == (200, 0, 50)
    from app.core import images

    assert images.is_dicom(no_ext)


def test_image_to_dicom_and_back(api, workdir):
    import pydicom

    src = workdir / "사진.png"
    Image.new("RGB", (40, 30), (10, 120, 230)).save(src)
    [dcm] = ok(api, "image_convert", [src], {"format": "dcm"})
    assert dcm.name == "사진_변환.dcm"
    ds = pydicom.dcmread(dcm)
    assert ds.Modality == "OT" and (ds.Rows, ds.Columns) == (30, 40) and ds.PhotometricInterpretation == "RGB"
    assert tuple(ds.pixel_array[5, 5]) == (10, 120, 230)
    [back] = ok(api, "image_convert", [dcm], {"format": "jpg"})
    with Image.open(back) as im:
        assert im.size == (40, 30)


def test_broken_dicom(api, workdir):
    bad = workdir / "깨진.dcm"
    bad.write_bytes(bytes(128) + b"DICM" + b"garbage")
    assert failed(api, "image_convert", [bad]) == "not_image"

# ---------- 용량·크기 줄이기 ----------

def test_resize_long_side_and_percent(api, photos):
    [a] = ok(api, "image_resize", [photos / IPHONE], {"mode": "long", "long_side": 1280})
    assert a.name == "아이폰 사진_줄이기.jpg"  # HEIC는 JPG로
    with Image.open(a) as im:
        assert im.size == (1280, 960)
    [b] = ok(api, "image_resize", [photos / IPHONE_PORTRAIT], {"mode": "percent", "percent": 25})
    with Image.open(b) as im:
        assert im.size == (756, 1008)


def test_resize_never_upscales(api, workdir):
    src = workdir / "작은 그림.png"
    Image.new("RGB", (300, 200), "blue").save(src)
    [out] = ok(api, "image_resize", [src], {"mode": "long", "long_side": 1920})
    with Image.open(out) as im:
        assert im.size == (300, 200) and im.format == "PNG"


@pytest.mark.parametrize("kb,fmt", [(300, "keep"), (150, "webp"), (40, "jpg")])
def test_resize_to_target_size(api, photos, kb, fmt):
    [out] = ok(api, "image_resize", [photos / IPHONE], {"mode": "target", "target_kb": kb, "format": fmt})
    assert out.stat().st_size <= kb * 1024


# ---------- 이름 일괄 변경 ----------

@pytest.fixture
def files3(workdir):
    names = ["b 사진.jpg", "a 사진.jpg", "c 메모.txt"]
    for i, n in enumerate(names):
        p = workdir / n
        p.write_text(n)
        ts = datetime(2026, 1, 10 + i, 12).timestamp()
        os.utime(p, (ts, ts))
    return [workdir / n for n in names]


def names(folder):
    return sorted(p.name for p in folder.iterdir())


def test_preview_matches_result_and_undo(api, files3):
    folder = files3[0].parent
    before = names(folder)
    opts = {"mode": "number", "name": "여행", "start": 1, "digits": "3"}
    preview = api.rename_preview([str(p) for p in files3], opts)
    assert [Path(s["new"]).name for s in preview] == ["여행_001.jpg", "여행_002.jpg", "여행_003.txt"]
    outs = ok(api, "file_rename", files3, opts)
    assert [o.name for o in outs] == [Path(s["new"]).name for s in preview]
    assert (folder / "여행_001.jpg").read_text() == "b 사진.jpg"  # 내용은 그대로, 순서는 넣은 순서
    assert api.rename_last()["count"] == 3
    assert api.rename_undo() == {"ok": True, "restored": 3, "skipped": 0}
    assert names(folder) == before
    assert api.rename_undo()["code"] == "nothing"


def test_number_without_name_keeps_original(api, files3):
    preview = api.rename_preview([str(p) for p in files3], {"mode": "number"})
    assert [Path(s["new"]).name for s in preview] == ["b 사진_01.jpg", "a 사진_02.jpg", "c 메모_03.txt"]


def test_date_modes(api, files3):
    p = api.rename_preview([str(files3[0])], {"mode": "date", "date_source": "modified", "date_format": "korean", "position": "back"})
    assert Path(p[0]["new"]).name == "b 사진_2026년 01월 10일.jpg"
    p = api.rename_preview([str(files3[1])], {"mode": "date", "date_format": "compact"})
    assert Path(p[0]["new"]).name == "20260111_a 사진.jpg"  # 찍은 날이 없으면 수정한 날


def test_date_taken_from_iphone_exif(api, photos):
    p = api.rename_preview([str(photos / IPHONE)], {"mode": "date"})
    assert Path(p[0]["new"]).name == "2023-02-21_아이폰 사진.heic"


def test_replace_and_conflicts(api, files3):
    folder = files3[0].parent
    (folder / "b 그림.jpg").write_text("이미 있는 파일")
    p = api.rename_preview([str(f) for f in files3], {"mode": "replace", "find": "사진", "replace": "그림"})
    assert [Path(s["new"]).name for s in p] == ["b 그림 (2).jpg", "a 그림.jpg", "c 메모.txt"]
    assert [s["changed"] for s in p] == [True, True, False]
    ok(api, "file_rename", files3, {"mode": "replace", "find": "사진", "replace": "그림"})
    assert (folder / "b 그림.jpg").read_text() == "이미 있는 파일"  # 있던 파일은 덮어쓰지 않음


def test_swap_names(api, workdir):
    a, b = workdir / "1.txt", workdir / "2.txt"
    a.write_text("A")
    b.write_text("B")
    # 2.txt, 1.txt 순서로 넣고 번호를 다시 매기면 서로 이름이 바뀐다
    ok(api, "file_rename", [b, a], {"mode": "number", "name": "x", "digits": "2"})
    assert (workdir / "x_01.txt").read_text() == "B" and (workdir / "x_02.txt").read_text() == "A"


def test_rename_errors(api, files3):
    assert failed(api, "file_rename", files3, {"mode": "replace", "find": ""}) == "no_find"
    assert failed(api, "file_rename", files3, {"mode": "replace", "find": "없는글자"}) == "nothing_to_rename"


def test_failure_rolls_back(monkeypatch, files3):
    folder = files3[0].parent
    before = names(folder)
    real = os.rename
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 5:  # 두 번째 단계에서 실패
            raise PermissionError("busy")
        return real(src, dst)

    monkeypatch.setattr(os, "rename", flaky)
    with pytest.raises(OSError):
        rename.apply([str(p) for p in files3], {"mode": "number"})
    monkeypatch.setattr(os, "rename", real)
    assert names(folder) == before
