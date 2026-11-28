"""압축(7-Zip: ZIP·7Z, 암호, 나눠 담기) / 풀기(7-Zip: ZIP·7Z·RAR·TAR·GZ…, ALZ는 직접, EGG는 아직).

- ZIP을 만들 때 이름을 UTF-8로 표시해서(한글 깨짐 방지) 맥·휴대폰에서도 이름이 바로 보인다.
- 옛 윈도우에서 만든 ZIP(이름이 CP949)은 풀 때 CP949로 읽는다.
- 결과는 임시 폴더에 만든 뒤 원본 옆으로 옮긴다(반쯤 만든 파일이 남지 않게).
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from app.core import alz
from app.core.jobs import ToolError

ARCHIVE_EXTS = {".zip", ".7z", ".rar", ".alz", ".egg", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst", ".cab", ".iso"}
_PERCENT = re.compile(r"^\s*(\d+)%")


def _is_archive(p: Path) -> bool:
    return p.is_file() and (p.suffix.lower() in ARCHIVE_EXTS or re.fullmatch(r"\.(zip|7z)\.0*1", "".join(p.suffixes[-2:]).lower()) is not None)


def _run_7z(ctx, args: list[str], span=(0.0, 1.0), password: str = "", name: str = "") -> list[str]:
    lines: list[str] = []

    def on_line(line: str) -> None:
        lines.append(line)
        m = _PERCENT.match(line)
        if m and not ctx.cancelled:
            ctx.progress(span[0] + (span[1] - span[0]) * int(m.group(1)) / 100)

    # 스위치는 명령 바로 뒤에(파일 목록 앞 "--" 뒤로 가면 파일 이름으로 읽힘), 출력은 UTF-8로
    code = ctx.run_engine("7zip", [args[0], "-y", "-bsp1", "-bb0", "-sccUTF-8", *args[1:]], on_line=on_line)
    text = "\n".join(lines)
    if code != 0:
        if re.search(r"Wrong password|Can not open encrypted archive|Data Error in encrypted", text, re.I):
            raise ToolError("wrong_password" if password else "need_password", "", name=name)
        if re.search(r"Can not open the file as archive|Unsupported", text, re.I):
            raise ToolError("not_archive", text[-300:])
        raise ToolError("archive_failed", text[-500:])
    return lines


def _extract(ctx, src: Path, password: str) -> None:
    out_root = ctx.new_output_dir(src.parent)
    stem = src.name.split(".")[0] if src.suffix.lower() in (".001",) else src.stem
    if stem.lower().endswith(".tar"):
        stem = stem[:-4]
    dest = out_root / stem
    dest.mkdir()
    ext = src.suffix.lower()
    if ext == ".egg":
        raise ToolError("egg_unsupported", "", name=src.name)
    if ext == ".alz":
        alz.extract(src, dest, password, lambda f: ctx.progress(f))
        return
    if ext == ".zip" and _extract_zip(ctx, src, dest, password):
        return
    _run_7z(ctx, ["x", str(src), f"-o{dest}", f"-p{password}"], password=password, name=src.name)
    # .tar.gz 처럼 두 겹이면 안쪽 tar도 푼다
    inner = list(dest.iterdir())
    if len(inner) == 1 and inner[0].suffix.lower() == ".tar":
        tar = inner[0]
        _run_7z(ctx, ["x", str(tar), f"-o{dest}"], (0.5, 1.0))
        tar.unlink()


def _extract_zip(ctx, src: Path, dest: Path, password: str) -> bool:
    """ZIP은 파이썬으로: UTF-8 표시가 없는 옛 ZIP 이름을 CP949로 읽는다(7-Zip은 CP437로 읽어 깨짐).
    파이썬이 못 여는 것(AES 암호 등)이면 False를 돌려 7-Zip에 넘긴다."""
    try:
        with zipfile.ZipFile(src, metadata_encoding="cp949") as z:
            infos = z.infolist()
            if any(i.flag_bits & 0x1 for i in infos) and not password:
                raise ToolError("need_password", "", name=src.name)
            total = sum(i.file_size for i in infos) or 1
            done = 0
            for info in infos:
                ctx.check_cancel()
                z.extract(info, dest, pwd=password.encode("utf-8") if password else None)
                done += info.file_size
                ctx.progress(done / total)
        return True
    except RuntimeError as exc:  # 암호가 틀림
        if "password" in str(exc).lower():
            raise ToolError("wrong_password", "", name=src.name) from exc
        return False
    except (NotImplementedError, zipfile.BadZipFile):
        for leftover in dest.iterdir():  # 7-Zip으로 다시
            if leftover.is_dir():
                import shutil

                shutil.rmtree(leftover)
            else:
                leftover.unlink()
        return False


def _compress(ctx, sources: list[Path], options) -> None:
    fmt = options.get("format", "zip")
    first = sources[0]
    name = f"{first.stem if first.is_file() else first.name}_압축.{fmt}"
    out_dir = ctx.new_output_dir(first.parent)
    args = ["a", f"-t{fmt}", str(out_dir / name)]
    if fmt == "zip":
        args.append("-mcu=on")  # 이름을 UTF-8로(한글 깨짐 방지)
    password = options.get("password") or ""
    # 화면에서 미리 걸러 입력되지 않는 글자(여기는 안전망): 7-Zip의 ZIP은 한글 암호를 받지 않고(7z는 됨),
    # 큰따옴표는 윈도우 명령줄에서 깨져 같은 암호로 풀 수 없게 된다.
    if '"' in password or (fmt == "zip" and not password.isascii()):
        raise ToolError("password_chars")
    if password:
        args += [f"-p{password}"] + (["-mem=AES256"] if fmt == "zip" else ["-mhe=on"])  # 7z는 파일 이름도 감춤
    split = options.get("split", "none")
    if split != "none":
        args.append(f"-v{split}")
    _run_7z(ctx, [*args, "--", *[str(s) for s in sources]])


def run(ctx, inputs, options):
    sources = [Path(p) for p in inputs]
    mode = options.get("mode", "auto")
    if mode == "auto":
        mode = "extract" if all(_is_archive(s) for s in sources) else "compress"
    if mode == "compress":
        _compress(ctx, sources, options)
        return
    archives = [s for s in sources if _is_archive(s)]
    if not archives:
        raise ToolError("not_archive", "", name=sources[0].name)
    for n, src in enumerate(archives):
        ctx.progress(n / len(archives))
        _extract(ctx, src, options.get("password") or "")
