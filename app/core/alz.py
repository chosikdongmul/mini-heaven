"""알집(ALZ) 풀기. 7-Zip이 ALZ를 못 열어서 직접 읽는다.

형식은 unalz(kippler, zlib 라이선스)와 그 Rust 판(alkegi/unalz, MIT)을 참고했다.
- 저장(0)·deflate(2) 압축, 암호(PKWARE 방식), 분할 압축(.alz + .a00, .a01 …), 한글 이름(CP949)을 지원한다.
- 알집의 고압축(bzip2 변형, 1)은 블록 체크섬을 뺀 독자 형식이라 아직 풀지 못한다 → ToolError("alz_bzip2").
"""

from __future__ import annotations

import io
import os
import struct
import zlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .jobs import ToolError

SIG_ALZ, SIG_LOCAL, SIG_CENTRAL, SIG_END, SIG_COMMENT, SIG_SPLIT = (
    0x015A4C41, 0x015A4C42, 0x015A4C43, 0x025A4C43, 0x015A4C45, 0x035A4C43)
ENCRYPTED, DATA_DESCR, ATTR_DIR = 0x01, 0x08, 0x10
VOLUME_HEADER, VOLUME_TRAILER = 8, 16


class Volumes(io.RawIOBase):
    """분할된 조각들을 이어 붙인 하나의 흐름처럼 읽는다(조각마다 붙은 머리·꼬리는 뺀다)."""

    def __init__(self, first: Path) -> None:
        paths = [first]
        i = 0
        while True:
            ext = f".{chr(ord('a') + i // 100)}{i % 100:02d}"
            nxt = next((p for p in (first.with_suffix(ext), first.with_suffix(ext.upper())) if p.is_file()), None)
            if nxt is None:
                break
            paths.append(nxt)
            i += 1
        self.parts: list[tuple[Path, int, int]] = []  # (경로, 실제 시작, 길이)
        for n, p in enumerate(paths):
            size = p.stat().st_size
            head = 0 if n == 0 else VOLUME_HEADER
            tail = VOLUME_TRAILER if n < len(paths) - 1 else 0
            self.parts.append((p, head, max(0, size - head - tail)))
        self.size = sum(length for _, _, length in self.parts)
        self.pos = 0
        self._files = [open(p, "rb") for p, _, _ in self.parts]
        with open(paths[-1], "rb") as fh:
            fh.seek(max(0, paths[-1].stat().st_size - 16))
            self.tail = fh.read(16)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def tell(self) -> int:
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            n = self.size - self.pos
        out = bytearray()
        while n > 0 and self.pos < self.size:
            offset = self.pos
            for (path, start, length), fh in zip(self.parts, self._files):
                if offset < length:
                    fh.seek(start + offset)
                    chunk = fh.read(min(n, length - offset))
                    break
                offset -= length
            else:
                break
            if not chunk:
                break
            out += chunk
            self.pos += len(chunk)
            n -= len(chunk)
        return bytes(out)

    def close(self) -> None:
        for fh in self._files:
            fh.close()
        super().close()


@dataclass
class Entry:
    name: str
    attribute: int
    dostime: int
    descriptor: int
    method: int
    crc: int
    packed: int
    size: int
    data_pos: int
    enc_check: bytes | None

    @property
    def is_dir(self) -> bool:
        return bool(self.attribute & ATTR_DIR)

    @property
    def encrypted(self) -> bool:
        return bool(self.descriptor & ENCRYPTED)


def read_entries(f: Volumes) -> list[Entry]:
    entries: list[Entry] = []
    comment_size = struct.unpack_from("<I", f.tail, 4)[0] if len(f.tail) >= 8 else 0
    first = True
    while True:
        raw = f.read(4)
        if len(raw) < 4:
            break
        sig = struct.unpack("<I", raw)[0]
        if first and sig != SIG_ALZ:
            raise ToolError("not_archive", "ALZ 머리가 없음")
        first = False
        if sig == SIG_ALZ:
            f.read(4)
        elif sig == SIG_LOCAL:
            name_len, attr, dostime, desc, _ = struct.unpack("<HBIBB", f.read(9))
            width = {0x00: 0, 0x10: 1, 0x20: 2, 0x40: 4, 0x80: 8}.get(desc & 0xF0)
            if width is None:
                raise ToolError("not_archive", "크기 칸 폭이 잘못됨")
            method = crc = packed = size = 0
            if width:
                method, _, crc = struct.unpack("<BBI", f.read(6))
                packed = int.from_bytes(f.read(width), "little")
                size = int.from_bytes(f.read(width), "little")
            if not 0 < name_len <= 4096:
                raise ToolError("not_archive", "이름 길이가 잘못됨")
            name = f.read(name_len).decode("cp949", "replace")
            check = f.read(12) if desc & ENCRYPTED else None
            entries.append(Entry(name, attr, dostime, desc, method, crc, packed, size, f.tell(), check))
            f.seek(packed, 1)
        elif sig == SIG_CENTRAL:
            f.read(12)
        elif sig == SIG_END:
            break
        elif sig == SIG_COMMENT:
            f.seek(max(0, comment_size - 4), 1)
        elif sig == SIG_SPLIT:
            continue
        else:
            break
    return entries


# ---------- 암호(PKWARE 전통 방식) ----------

_CRC = [0] * 256
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xEDB88320 if _c & 1 else _c >> 1
    _CRC[_i] = _c


class ZipCrypto:
    def __init__(self, password: bytes) -> None:
        self.k0, self.k1, self.k2 = 305419896, 591751049, 878082192
        for b in password:
            self._update(b)

    def _update(self, c: int) -> None:
        self.k0 = _CRC[(self.k0 ^ c) & 0xFF] ^ (self.k0 >> 8)
        self.k1 = ((self.k1 + (self.k0 & 0xFF)) * 134775813 + 1) & 0xFFFFFFFF
        self.k2 = _CRC[(self.k2 ^ (self.k1 >> 24)) & 0xFF] ^ (self.k2 >> 8)

    def decrypt(self, data: bytes) -> bytes:
        out = bytearray(len(data))
        for i, b in enumerate(data):
            t = (self.k2 | 2) & 0xFFFF
            c = b ^ (((t * (t ^ 1)) >> 8) & 0xFF)
            self._update(c)
            out[i] = c
        return bytes(out)


def _dos_time(v: int) -> float | None:
    try:
        return datetime((v >> 25) + 1980, (v >> 21) & 0xF, (v >> 16) & 0x1F, (v >> 11) & 0x1F,
                        (v >> 5) & 0x3F, (v & 0x1F) * 2).timestamp()
    except ValueError:
        return None


def _safe_target(root: Path, name: str) -> Path:
    """압축 안의 이름이 바깥 폴더를 가리키지 못하게(../, 드라이브 문자 막기)."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".", "..") and ":" not in p]
    target = root.joinpath(*parts) if parts else root / "이름없음"
    if root.resolve() not in target.resolve().parents and target.resolve() != root.resolve():
        raise ToolError("not_archive", f"위험한 경로: {name}")
    return target


def extract(archive: Path, dest: Path, password: str = "", progress: Callable[[float], None] | None = None) -> int:
    """dest 폴더에 풀고 푼 파일 수를 돌려준다."""
    f = Volumes(archive)
    try:
        entries = read_entries(f)
        if not entries:
            raise ToolError("not_archive", "비어 있거나 ALZ가 아님")
        total = sum(e.size for e in entries) or 1
        done = count = 0
        for e in entries:
            target = _safe_target(dest, e.name)
            if e.is_dir:
                target.mkdir(parents=True, exist_ok=True)
                continue
            if e.method == 1:
                raise ToolError("alz_bzip2", "", name=archive.name)
            if e.method not in (0, 2):
                raise ToolError("not_archive", f"알 수 없는 압축 방식 {e.method}")
            f.seek(e.data_pos)
            data = f.read(e.packed)
            if e.encrypted:
                if not password:
                    raise ToolError("need_password", "", name=archive.name)
                crypto = ZipCrypto(password.encode("cp949", "replace"))
                head = crypto.decrypt(e.enc_check or b"")
                expected = (e.dostime >> 8) & 0xFF if e.descriptor & DATA_DESCR else (e.crc >> 24) & 0xFF
                if head[-1:] != bytes([expected]):
                    raise ToolError("wrong_password", "", name=archive.name)
                data = crypto.decrypt(data)
            if e.method == 2:
                data = zlib.decompressobj(-15).decompress(data)
            if (zlib.crc32(data) & 0xFFFFFFFF) != e.crc:
                raise ToolError("archive_broken", e.name, name=archive.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            stamp = _dos_time(e.dostime)
            if stamp:
                os.utime(target, (stamp, stamp))
            count += 1
            done += e.size
            if progress:
                progress(done / total)
        return count
    finally:
        f.close()
