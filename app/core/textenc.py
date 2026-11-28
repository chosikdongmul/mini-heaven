"""글 파일 인코딩 알아내기와 깨진 한글 되살리기(인코딩 고치기·글자 수 세기가 함께 쓴다).

- BOM이 있으면 그대로 믿는다(UTF-8, UTF-16).
- 없으면 UTF-8로 엄격하게 읽어 보고, 안 되면 CP949(EUC-KR을 포함)로 읽는다.
- 이미 한 번 잘못 읽혀 저장된 글(예: "ì•ˆë…•", "¾È³ç")은 거꾸로 되돌려 보고, 한글이 더 자연스러워질 때만 고친다.
"""

from __future__ import annotations

from dataclasses import dataclass

LABELS = {"utf-8": "UTF-8", "utf-8-bom": "UTF-8 (BOM)", "cp949": "CP949 (EUC-KR)", "utf-16": "UTF-16"}
# 한 번 잘못 읽힌 글을 되돌려 볼 조합: (잘못 읽은 인코딩, 원래 인코딩)
REPAIRS = [("cp1252", "utf-8"), ("latin-1", "utf-8"), ("cp949", "utf-8"), ("latin-1", "cp949"), ("cp1252", "cp949")]
SAMPLE = 200_000


@dataclass
class Decoded:
    text: str
    encoding: str  # LABELS 의 키
    repaired: str | None = None  # 고친 경우 "cp1252>utf-8" 꼴


class UnknownEncoding(ValueError):
    pass


def _decode(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace"), "utf-8-bom"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace"), "utf-16"
    if len(data) >= 4 and len(data) % 2 == 0:
        odd_zero = data[1::2].count(0) / (len(data) // 2)
        if odd_zero > 0.3 and data[0::2].count(0) / (len(data) // 2) < 0.05:  # BOM 없는 UTF-16(영문이 많은 글)
            return data.decode("utf-16-le", "replace"), "utf-16"
    for enc in ("utf-8", "cp949"):
        try:
            return _strict(data, enc), enc
        except UnicodeDecodeError as exc:
            last = exc
    raise UnknownEncoding(str(last))


def _strict(data: bytes, enc: str) -> str:
    """엄격하게 읽되, 앞부분만 잘라 읽어 마지막 글자가 반쯤 잘린 경우는 봐준다."""
    try:
        return data.decode(enc)
    except UnicodeDecodeError as exc:
        if exc.reason == "unexpected end of data" or (exc.start >= len(data) - 3 and enc == "utf-8"):
            return data[: exc.start].decode(enc)
        raise


def _common_hangul(ch: str) -> bool:
    """자주 쓰는 한글 2,350자(KS X 1001)인지. 깨진 글에는 드문 글자가 많이 섞인다."""
    try:
        ch.encode("euc-kr")
        return True
    except UnicodeEncodeError:
        return False


def score(text: str) -> float:
    good = weird = 0
    for ch in text:
        o = ord(ch)
        if 0xAC00 <= o <= 0xD7A3:
            if _common_hangul(ch):
                good += 1
            else:
                weird += 1
        elif 0x80 <= o <= 0x24F or 0x4E00 <= o <= 0x9FFF or 0xE000 <= o <= 0xF8FF or o == 0xFFFD:
            weird += 1
    return good - 2 * weird


def _to_bytes(text: str, wrong: str) -> bytes:
    """잘못 읽은 글을 원래 바이트로. 윈도우는 CP1252에 없는 바이트(0x81 등)를 U+0081 같은 제어 문자로 읽으므로 그것도 되돌린다."""
    if wrong != "cp1252":
        return text.encode(wrong)
    out = bytearray()
    for ch in text:
        try:
            out += ch.encode("cp1252")
        except UnicodeEncodeError:
            if 0x80 <= ord(ch) <= 0x9F:
                out.append(ord(ch))
            else:
                raise
    return bytes(out)


def repair(text: str) -> tuple[str, str] | None:
    """잘못 읽힌 채 저장된 글이면 (되살린 글, "잘못>원래")"""
    sample = text[:SAMPLE]
    base = score(sample)
    best = None
    for wrong, right in REPAIRS:
        try:
            fixed = _to_bytes(sample, wrong).decode(right)
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        s = score(fixed)
        if s > base + max(2, len(sample) * 0.01) and (best is None or s > best[0]):
            best = (s, wrong, right)
    if best is None:
        return None
    _, wrong, right = best
    try:
        return _to_bytes(text, wrong).decode(right), f"{wrong}>{right}"
    except (UnicodeEncodeError, UnicodeDecodeError):
        return None


def read(data: bytes, fix: bool = True) -> Decoded:
    text, enc = _decode(data)
    if fix:
        fixed = repair(text)
        if fixed:
            return Decoded(fixed[0], enc, fixed[1])
    return Decoded(text, enc)
