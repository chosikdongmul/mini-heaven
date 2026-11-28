"""인코딩 고치기: 인코딩을 알아내 읽고(깨진 한글은 되살리고), 고른 형식으로 새 파일에 쓴다. 줄 바꿈은 그대로 둔다."""

from __future__ import annotations

from pathlib import Path

from app.core import textenc
from app.core.jobs import ToolError

MAX_BYTES = 200 * 1024 * 1024
TARGET_ENC = {"utf8_bom": "utf-8-bom", "utf8": "utf-8", "cp949": "cp949"}


def load(src: Path) -> textenc.Decoded:
    if src.stat().st_size > MAX_BYTES:
        raise ToolError("text_too_big", "", name=src.name)
    try:
        d = textenc.read(src.read_bytes())
    except textenc.UnknownEncoding as exc:
        raise ToolError("unknown_encoding", str(exc), name=src.name) from exc
    if "\x00" in d.text[:8192]:
        raise ToolError("not_text", "", name=src.name)  # 그림·실행 파일 같은 것
    return d


def preview(path: str) -> dict:
    """화면에 보여 줄 앞부분과 알아낸 인코딩"""
    d = load(Path(path))
    return {"encoding": textenc.LABELS[d.encoding], "repaired": bool(d.repaired), "lines": d.text[:4000].splitlines()[:12]}


def encode(text: str, target: str, name: str) -> bytes:
    if target == "cp949":
        try:
            return text.encode("cp949")
        except UnicodeEncodeError:
            bad = sorted({ch for ch in text if not _cp949_ok(ch)})
            raise ToolError("cp949_unsupported", "", name=name, chars=" ".join(bad[:8])) from None
    data = text.encode("utf-8")
    return b"\xef\xbb\xbf" + data if target == "utf8_bom" else data


def _cp949_ok(ch: str) -> bool:
    try:
        ch.encode("cp949")
        return True
    except UnicodeEncodeError:
        return False


def run(ctx, inputs, options):
    target = options.get("target", "utf8_bom")
    src = Path(inputs[0])
    d = load(src)
    ascii_only = d.text.isascii()
    # 영문만 있는 UTF-8은 CP949로 바꿔도 바이트가 같다
    same = TARGET_ENC[target] == d.encoding or (ascii_only and d.encoding == "utf-8" and target == "cp949")
    if same and not d.repaired:
        raise ToolError("same_encoding", "", name=src.name, encoding=textenc.LABELS[TARGET_ENC[target]])
    data = encode(d.text, target, src.name)
    ctx.progress(0.5)
    ctx.new_output(src).write_bytes(data)
    after = textenc.LABELS[TARGET_ENC[target]]
    if d.repaired:
        ctx.note("encoding_repaired", before=textenc.LABELS[d.encoding], after=after)
    else:
        ctx.note("encoding_changed", before=textenc.LABELS[d.encoding], after=after)
