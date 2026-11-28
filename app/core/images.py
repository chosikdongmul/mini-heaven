"""그림 도우미(Pillow + pillow-heif + pydicom): 열기(HEIC·DICOM 포함, 방향 바로잡기), 저장(형식별 설정, DICOM 포함), 촬영 날짜."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .jobs import ToolError

_heif_ready = False

EXIF_ORIENTATION = 0x0112
EXIF_DATETIME_ORIGINAL = 0x9003
EXIF_IFD = 0x8769

FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP", ".gif": "GIF", ".tif": "TIFF", ".tiff": "TIFF"}


def _heif() -> None:
    global _heif_ready
    if not _heif_ready:
        import pillow_heif

        pillow_heif.register_heif_opener()
        _heif_ready = True


def is_dicom(path: str | Path) -> bool:
    """의료 영상 DICOM: 128바이트 머리말 뒤에 'DICM'. 확장자(.dcm)만 맞고 머리말이 없는 옛 파일도 받는다."""
    p = Path(path)
    try:
        with open(p, "rb") as f:
            f.seek(128)
            if f.read(4) == b"DICM":
                return True
    except OSError:
        return False
    return p.suffix.lower() in (".dcm", ".dicom")


def _open_dicom(p: Path) -> Image.Image:
    """DICOM 을 보기 좋은 8비트 그림으로. 흑백은 촬영 장비 값(Rescale) → 밝기 창(Window)을 적용하고,
    창 정보가 없으면 가장 어두운~밝은 값을 펴서 쓴다. 여러 장(동영상·단층 묶음)이면 첫 장."""
    import numpy as np
    import pydicom
    from pydicom.pixels import apply_modality_lut, apply_voi_lut

    try:
        ds = pydicom.dcmread(p, force=True)
        if "PixelData" not in ds:
            raise ToolError("not_image", "DICOM 안에 그림이 없음", name=p.name)
        arr = ds.pixel_array  # 압축(JPEG·JPEG 2000·RLE)은 pylibjpeg 가 푼다, YBR 은 RGB 로
    except ToolError:
        raise
    except Exception as exc:  # 모르는 압축 방식, 깨진 파일 등
        raise ToolError("not_image", f"DICOM: {exc}", name=p.name) from exc
    samples = int(ds.get("SamplesPerPixel", 1))
    if int(ds.get("NumberOfFrames", 1) or 1) > 1:
        arr = arr[0]
    if samples == 3:
        arr = arr.astype(np.float64)
        lo, hi = float(arr.min()), float(arr.max())
        if arr.dtype != np.uint8 and hi > 255:
            arr = (arr - lo) / max(hi - lo, 1) * 255
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    values = apply_modality_lut(arr, ds).astype(np.float64)
    if "WindowCenter" in ds or "VOILUTSequence" in ds:
        values = apply_voi_lut(values, ds, index=0).astype(np.float64)
    lo, hi = float(values.min()), float(values.max())
    gray = (values - lo) / (hi - lo) * 255 if hi > lo else np.zeros_like(values)
    if str(ds.get("PhotometricInterpretation", "")).upper() == "MONOCHROME1":
        gray = 255 - gray  # MONOCHROME1 은 값이 클수록 어둡다
    return Image.fromarray(np.clip(np.round(gray), 0, 255).astype(np.uint8), "L")


def encode_dicom(img: Image.Image) -> bytes:
    """그림을 DICOM(2차 캡처, 압축 없음)으로. 환자 정보는 비워 둔다."""
    import numpy as np
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

    img = _flatten(img)
    arr = np.asarray(img)
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = SecondaryCaptureImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID, ds.SeriesInstanceUID = generate_uid(), generate_uid()
    ds.Modality, ds.ConversionType = "OT", "WSD"
    ds.PatientName, ds.PatientID = "", ""
    now = datetime.now()
    ds.ContentDate, ds.ContentTime = now.strftime("%Y%m%d"), now.strftime("%H%M%S")
    ds.Rows, ds.Columns = img.height, img.width
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 8, 8, 7, 0
    if img.mode == "L":
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    else:
        ds.SamplesPerPixel, ds.PhotometricInterpretation, ds.PlanarConfiguration = 3, "RGB", 0
    ds.PixelData = np.ascontiguousarray(arr).tobytes()
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def open_image(path: str | Path) -> tuple[Image.Image, dict]:
    """그림을 열고 EXIF 방향대로 돌려 둔다. meta: exif(bytes, 방향은 1로), icc_profile."""
    _heif()
    p = Path(path)
    if is_dicom(p):
        return _open_dicom(p), {}
    try:
        img = Image.open(p)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ToolError("not_image", str(exc), name=p.name) from exc
    if getattr(img, "n_frames", 1) > 1:
        img.seek(0)  # 연속 사진·움직이는 그림은 첫 장
    exif = img.getexif()
    img = ImageOps.exif_transpose(img) or img
    meta = {"icc_profile": img.info.get("icc_profile")}
    if exif:
        exif[EXIF_ORIENTATION] = 1  # 이미 돌려 놓았으니 다시 돌지 않게
        meta["exif"] = exif.tobytes()
    return img, meta


def _flatten(img: Image.Image) -> Image.Image:
    """투명한 부분은 흰 바탕으로(JPG는 투명을 못 담는다)."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB") if img.mode not in ("RGB", "L") else img


def encode(img: Image.Image, ext: str, meta: dict, quality: int = 90) -> bytes:
    ext = ext.lower()
    if ext == ".dcm":
        return encode_dicom(img)
    fmt = FORMATS.get(ext, "JPEG")
    kwargs: dict = {}
    if meta.get("icc_profile"):
        kwargs["icc_profile"] = meta["icc_profile"]
    if meta.get("exif") and fmt in ("JPEG", "WEBP", "PNG", "TIFF"):
        kwargs["exif"] = meta["exif"]
    if fmt == "JPEG":
        img = _flatten(img)
        kwargs.update(quality=int(quality), optimize=True, subsampling="4:2:0" if quality < 95 else "4:4:4")
    elif fmt == "WEBP":
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        kwargs.update(quality=int(quality), method=4)
    elif fmt == "PNG":
        if img.mode not in ("RGB", "RGBA", "L", "LA", "P", "I;16"):
            img = img.convert("RGBA")
        kwargs.update(optimize=True)
    elif fmt == "BMP":
        img = _flatten(img)
    buf = io.BytesIO()
    img.save(buf, fmt, **kwargs)
    return buf.getvalue()


def output_ext(src: Path, wanted: str | None) -> str:
    """'keep'이면 원본 형식, HEIC처럼 흔히 못 여는 형식은 JPG로."""
    if wanted and wanted != "keep":
        return "." + wanted
    ext = src.suffix.lower()
    return ext if ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp") else ".jpg"


def as_png_data_url(path: str | Path, remove_white: bool = False, max_side: int = 1200) -> str:
    """도장·서명 그림을 PNG data URL로. remove_white면 흰 바탕을 투명하게(스캔한 도장)."""
    import base64

    img, _ = open_image(path)
    img = img.convert("RGBA")
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    if remove_white:
        px = img.load()
        for y in range(img.height):
            for x in range(img.width):
                r, g, b, a = px[x, y]
                light = min(r, g, b)
                if light > 235:
                    px[x, y] = (r, g, b, 0)
                elif light > 200:
                    px[x, y] = (r, g, b, int(a * (235 - light) / 35))
    bbox = img.getchannel("A").getbbox()
    if bbox:
        img = img.crop(bbox)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def taken_date(path: str | Path) -> datetime | None:
    """사진의 촬영 날짜(EXIF DateTimeOriginal). 없으면 None."""
    _heif()
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            raw = exif.get_ifd(EXIF_IFD).get(EXIF_DATETIME_ORIGINAL) or exif.get(0x0132)
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    try:
        return datetime.strptime(str(raw).strip("\x00 "), "%Y:%m:%d %H:%M:%S") if raw else None
    except ValueError:
        return None
