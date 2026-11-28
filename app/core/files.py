"""파일 종류 알아내기와 결과 파일 이름 정하기."""

from __future__ import annotations

import fnmatch
import mimetypes
import os
import re
import uuid
from pathlib import Path

# mimetypes가 모르거나 윈도우 레지스트리 값이 들쭉날쭉한 확장자는 직접 정한다
_EXTRA_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
    ".mkv": "video/x-matroska", ".webm": "video/webm", ".wmv": "video/x-ms-wmv", ".flv": "video/x-flv",
    ".ts": "video/mp2t", ".3gp": "video/3gpp",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
    ".flac": "audio/flac", ".ogg": "audio/ogg", ".opus": "audio/opus", ".wma": "audio/x-ms-wma",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
    ".bmp": "image/bmp", ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
    ".tif": "image/tiff", ".tiff": "image/tiff", ".dcm": "application/dicom",
    ".pdf": "application/pdf",
    ".hwp": "application/x-hwp", ".hwpx": "application/hwp+zip",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".doc": "application/msword", ".xls": "application/vnd.ms-excel", ".ppt": "application/vnd.ms-powerpoint",
    ".zip": "application/zip", ".7z": "application/x-7z-compressed", ".rar": "application/vnd.rar",
    ".alz": "application/x-alz", ".egg": "application/x-egg",
    ".txt": "text/plain", ".csv": "text/csv", ".srt": "application/x-subrip",
}

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
PARTIAL_MARK = ".mh-partial"



def hide(path: str | os.PathLike) -> None:
    """탐색기에서 안 보이게(숨김 속성). 실패해도 괜찮다."""
    try:
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2)
    except (AttributeError, OSError):
        pass

def mime_of(path: str | os.PathLike) -> str:
    p = Path(path)
    if p.is_dir():
        return "inode/directory"
    ext = p.suffix.lower()
    if ext in _EXTRA_TYPES:
        return _EXTRA_TYPES[ext]
    guessed, _ = mimetypes.guess_type(p.name)
    return guessed or "application/octet-stream"


def matches(path: str | os.PathLike, patterns: list[str]) -> bool:
    """매니페스트 inputs 패턴과 맞는지. "video/*" 같은 MIME 패턴이나 ".hwp" 같은 확장자를 쓴다."""
    mime = mime_of(path)
    ext = Path(path).suffix.lower()
    for pattern in patterns:
        pattern = pattern.lower()
        if pattern.startswith("."):
            if ext == pattern:
                return True
        elif pattern == "*/*":
            if mime != "inode/directory":
                return True
        elif fnmatch.fnmatchcase(mime, pattern):
            return True
    return False


def safe_part(text: str) -> str:
    """파일 이름에 못 쓰는 글자만 바꾼다. 한글·띄어쓰기·이모지는 그대로 둔다."""
    cleaned = _INVALID_CHARS.sub("_", text).strip().rstrip(".")
    return cleaned or "결과"


def unique_path(path: Path) -> Path:
    """같은 이름이 있으면 `이름 (2).확장자`, `이름 (3).확장자` … 처럼 번호를 붙인다."""
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    n = 2
    while True:
        candidate = path.with_name(f"{stem} ({n}){suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def output_name(source: str | os.PathLike, task: str, ext: str | None = None) -> str:
    """`원본이름_작업명.확장자`. ext를 안 주면 원본 확장자를 쓴다."""
    src = Path(source)
    if ext is None:
        ext = src.suffix
    elif ext and not ext.startswith("."):
        ext = "." + ext
    return f"{safe_part(src.stem)}_{safe_part(task)}{ext}"


def partial_path(final: Path) -> Path:
    """작업 중에 쓰는 임시 파일. 확장자는 그대로 둬서 FFmpeg 같은 엔진이 형식을 알아보게 한다."""
    token = uuid.uuid4().hex[:8]
    return final.with_name(f"{final.stem}{PARTIAL_MARK}-{token}{final.suffix}")


def short_path(path: Path | str) -> str:
    """윈도우 짧은 경로(8.3). 한글·공백·이모지가 든 경로를 옛 방식으로 파일을 여는 프로그램에 넘길 때 쓴다."""
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024):
            return buf.value
    except (OSError, AttributeError):
        pass
    return str(path)


def is_writable_dir(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".mh-write-test-{uuid.uuid4().hex[:6]}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False
