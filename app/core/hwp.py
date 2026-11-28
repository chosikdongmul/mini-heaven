"""한글(HWP·HWPX) 도우미: 모드 고르기, 암호 확인, 미리보기 그림, 한컴 자동화.

- 고품질 모드: 이 PC에 한컴오피스 한글이 있으면 한글 프로그램이 직접 변환한다(COM 자동화).
- 기본 모드: 한컴이 없으면 오픈소스로 변환한다.
    HWP → HWPX, HWP·HWPX → 텍스트: hwp2hwpx/hwplib/hwpxlib (Java, vendor/hwp2hwpx)
    HWP·HWPX → PDF·DOCX: LibreOffice + H2Orestart 확장
  기본 모드는 서식이 깨질 수 있어서 화면에 알리고 변환 전후를 나란히 보여 준다.
"""

from __future__ import annotations

import base64
import struct
import threading
import zipfile
from pathlib import Path

import olefile

from .jobs import ToolError

PASSWORD_BIT = 1 << 1
DISTRIBUTION_BIT = 1 << 2

_lock = threading.Lock()


# ---------- 모드 ----------

def hancom_available() -> bool:
    """한컴오피스 한글의 자동화 개체가 등록돼 있는지."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"HWPFrame.HwpObject\CLSID"):
            return True
    except OSError:
        return False


def mode() -> str:
    return "hancom" if hancom_available() else "basic"


# ---------- 파일 살펴보기 ----------

def inspect(path: str | Path) -> dict:
    """{"kind": "hwp"|"hwpx", "password": bool, "distribution": bool}. 한글 파일이 아니면 ToolError."""
    p = Path(path)
    if p.suffix.lower() == ".hwpx":
        try:
            with zipfile.ZipFile(p) as z:
                names = set(z.namelist())
                manifest = z.read("META-INF/manifest.xml").decode("utf-8", "replace") if "META-INF/manifest.xml" in names else ""
        except (zipfile.BadZipFile, OSError) as exc:
            raise ToolError("not_hwp", str(exc), name=p.name) from exc
        if "Contents/content.hpf" not in names and "mimetype" not in names:
            raise ToolError("not_hwp", "", name=p.name)
        return {"kind": "hwpx", "password": "encryption-data" in manifest, "distribution": False}
    try:
        with olefile.OleFileIO(str(p)) as ole:
            header = ole.openstream("FileHeader").read(40)
    except (OSError, ValueError) as exc:
        raise ToolError("not_hwp", str(exc), name=p.name) from exc
    if not header.startswith(b"HWP Document File") or len(header) < 40:
        raise ToolError("not_hwp", "", name=p.name)
    props = struct.unpack_from("<I", header, 36)[0]
    return {"kind": "hwp", "password": bool(props & PASSWORD_BIT), "distribution": bool(props & DISTRIBUTION_BIT)}


def preview_image(path: str | Path) -> str | None:
    """한글 파일 안에 들어 있는 첫 쪽 미리보기 그림(data URL)."""
    p = Path(path)
    try:
        if p.suffix.lower() == ".hwpx":
            with zipfile.ZipFile(p) as z:
                name = next((n for n in z.namelist() if n.lower().startswith("preview/prvimage")), None)
                data = z.read(name) if name else None
        else:
            with olefile.OleFileIO(str(p)) as ole:
                data = ole.openstream("PrvImage").read() if ole.exists("PrvImage") else None
    except (OSError, ValueError, zipfile.BadZipFile):
        return None
    if not data:
        return None
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/gif" if data.startswith(b"GIF") else "image/bmp"
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


# ---------- 고품질 모드: 한컴 자동화 ----------

# SaveAs 형식 이름(한글 자동화 문서 기준)
HANCOM_FORMATS = {"pdf": "PDF", "hwpx": "HWPX", "docx": "OOXML", "txt": "UNICODE", "hwp": "HWP"}


def hancom_convert(src: Path, out: Path, target: str) -> None:
    """한글 프로그램을 보이지 않게 띄워 변환한다. 한 번에 하나씩."""
    import pythoncom
    import win32com.client

    with _lock:
        pythoncom.CoInitialize()
        hwp = None
        try:
            hwp = win32com.client.DispatchEx("HWPFrame.HwpObject")
            try:
                hwp.XHwpWindows.Item(0).Visible = False
            except Exception:
                pass
            # 파일 접근 보안 모듈이 등록돼 있으면 '접근 허용' 창 없이 연다(없으면 처음 한 번 묻는다)
            try:
                hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
            except Exception:
                pass
            hwp.SetMessageBoxMode(0x00020021)  # 대화 상자는 '확인/예'로 자동 응답
            if not hwp.Open(str(src), "", "forceopen:true;versionwarning:false"):
                raise ToolError("convert_failed", "Open", name=src.name)
            if not hwp.SaveAs(str(out), HANCOM_FORMATS[target], ""):
                raise ToolError("convert_failed", "SaveAs", name=src.name)
        except ToolError:
            raise
        except Exception as exc:  # COM 오류
            raise ToolError("convert_failed", str(exc), name=src.name) from exc
        finally:
            if hwp is not None:
                try:
                    hwp.Clear(1)
                    hwp.Quit()
                except Exception:
                    pass
            pythoncom.CoUninitialize()


# ---------- 기본 모드: Java 도구 ----------

def java_tool(ctx, command: str, src: Path, out: Path | None = None) -> list[str]:
    """vendor/hwp2hwpx 의 MiniHeavenHwp 를 실행한다.

    Java는 윈도우 명령줄의 경로를 시스템 코드 페이지(CP949)로 읽어서 이모지 같은 글자가 깨진다.
    그래서 임시 폴더에 영문 이름으로 복사해 넘기고, 결과를 원래 자리로 옮긴다."""
    import shutil
    import tempfile

    from . import engines

    jar = engines.require("hwp2hwpx")
    classpath = str(jar.parent / "*")
    lines: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mh-hwp-") as tmp:
        safe_in = Path(tmp) / ("in" + src.suffix.lower())
        shutil.copy2(src, safe_in)
        safe_out = Path(tmp) / ("out" + out.suffix.lower()) if out is not None else None
        args = ["-Dfile.encoding=UTF-8", "-cp", classpath, "MiniHeavenHwp", command, str(safe_in)]
        if safe_out is not None:
            args.append(str(safe_out))
        code = ctx.run_engine("java", args, on_line=lines.append)
        if code != 0 or not any(l.startswith("OK") for l in lines):
            if any("ERROR encrypted" in l for l in lines):
                raise ToolError("encrypted", "", name=src.name)
            raise ToolError("convert_failed", "\n".join(lines[-8:]), name=src.name)
        if safe_out is not None:
            shutil.move(str(safe_out), str(out))
    return lines
