r"""LibreOffice(문서 → PDF, 한글 기본 모드) 실행.

- 사용자 PC에 따로 깔린 LibreOffice와 섞이지 않게 앱 전용 프로필(%APPDATA%\MiniHeaven\lo-profile)을 쓴다.
- LibreOffice는 같은 프로필로 동시에 둘을 띄우면 서로 막으므로 한 번에 하나씩 실행한다.
- H2Orestart(HWP·HWPX 가져오기) 확장은 Java가 필요하다 → JAVA_HOME을 앱의 Java로 맞춘다.
"""

from __future__ import annotations

import os
import subprocess
import threading
import zipfile
from pathlib import Path

from . import engines, paths

_lock = threading.Lock()
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# --convert-to 에 쓰는 이름
FILTERS = {
    "pdf": "pdf",
    "docx": "docx:MS Word 2007 XML",
    "txt": "txt:Text (encoded):UTF8",
    "odt": "odt",
}


def profile_url() -> str:
    folder = paths.data_dir() / "lo-profile"
    folder.mkdir(parents=True, exist_ok=True)
    return folder.resolve().as_uri()


def env() -> dict[str, str]:
    e = dict(os.environ)
    java = engines.find("java")
    if java:
        e["JAVA_HOME"] = str(java.parent.parent)
        e["PATH"] = str(java.parent) + os.pathsep + e.get("PATH", "")
    return e


def soffice_args(src: Path, outdir: Path, target: str) -> list[str]:
    return [
        "--headless", "--invisible", "--norestore", "--nologo", "--nodefault", "--nolockcheck",
        f"-env:UserInstallation={profile_url()}",
        "--convert-to", FILTERS[target], "--outdir", str(outdir), str(src),
    ]


def convert(ctx, src: Path, outdir: Path, target: str, on_line=None) -> Path:
    """src를 target(pdf/docx/txt/odt) 형식으로 outdir에 만든다. 만든 파일 경로를 돌려준다."""
    from .jobs import ToolError

    outdir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def collect(line: str) -> None:
        lines.append(line)
        if on_line:
            on_line(line)

    with _lock:
        code = ctx.run_engine("libreoffice", soffice_args(src, outdir, target), on_line=collect, env=env())
    ext = "." + FILTERS[target].split(":")[0].strip('"')
    produced = outdir / (src.stem + ext)
    if code != 0 or not produced.is_file() or produced.stat().st_size == 0:
        raise ToolError("convert_failed", "\n".join(lines[-10:]), name=src.name)
    return produced


def is_encrypted(path: Path) -> bool:
    """암호가 걸린 문서인지(오피스·ODF·한글). 모르는 형식이면 False."""
    ext = path.suffix.lower()
    if ext in (".hwp", ".hwpx"):
        from . import hwp

        return hwp.inspect(path)["password"]
    if ext in (".odt", ".ods", ".odp"):
        try:
            with zipfile.ZipFile(path) as z:
                return b"encryption-data" in z.read("META-INF/manifest.xml")
        except (zipfile.BadZipFile, KeyError, OSError):
            return False
    try:
        import msoffcrypto

        with open(path, "rb") as fh:
            return bool(msoffcrypto.OfficeFile(fh).is_encrypted())
    except Exception:
        return False


def install_extension(oxt: Path) -> None:
    """LibreOffice 폴더 안에 확장을 넣는다(--shared)."""
    soffice = engines.require("libreoffice")
    unopkg = soffice.with_name("unopkg.com")
    out = subprocess.run(
        [str(unopkg), "add", "--shared", "--force", "--suppress-license", f"-env:UserInstallation={profile_url()}", str(oxt)],
        capture_output=True, env=env(), creationflags=_NO_WINDOW, timeout=600,
    )
    if out.returncode != 0:
        from .updater import UpdateError

        raise UpdateError("install", (out.stdout + out.stderr).decode("utf-8", "replace")[-500:])
