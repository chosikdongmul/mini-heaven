"""앱이 쓰는 폴더 위치. 다른 모듈은 경로를 직접 만들지 않고 여기서 가져간다."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "미니프로그램천국"
APP_ID = "MiniHeaven"
VERSION = "0.7.8"
MAKER = "chosikdongmul"                      # 만든 사람(Darkroom 과 같은 이름·마크)
MAKER_URL = "https://github.com/chosikdongmul"


def _root() -> Path:
    # PyInstaller로 묶으면 번들 폴더, 개발 중에는 저장소 루트
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


ROOT = _root()
TOOLS_DIR = ROOT / "app" / "tools"
THEMES_DIR = ROOT / "themes"
CHARACTER_DIR = ROOT / "assets" / "character"
BRAND_DIR = ROOT / "assets" / "brand"
UI_DIST = ROOT / "ui" / "dist"
VENDOR_DIR = ROOT / "vendor"


def engines_dir() -> Path:
    override = os.environ.get("MINIHEAVEN_ENGINES")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "engines"
    return ROOT / "engines"


def data_dir() -> Path:
    """설정·기록이 들어가는 곳. 재설치해도 남도록 %APPDATA% 아래."""
    override = os.environ.get("MINIHEAVEN_HOME")
    if override:
        path = Path(override)
    else:
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def _known_folder(folder_id: str, fallback: str) -> Path:
    """윈도우 알려진 폴더(사용자가 위치를 옮겼어도 따라감)."""
    try:
        import ctypes

        guid = (ctypes.c_byte * 16)()
        ctypes.oledll.ole32.CLSIDFromString(folder_id, ctypes.byref(guid))
        out = ctypes.c_wchar_p()
        ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out))
        path = Path(out.value)
        ctypes.windll.ole32.CoTaskMemFree(out)
        return path
    except (OSError, AttributeError, TypeError):
        return Path.home() / fallback


def downloads_dir() -> Path:
    return _known_folder("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads")


def pictures_dir() -> Path:
    return _known_folder("{33E28130-4E1E-4676-835A-98395C3BC3BB}", "Pictures")


def documents_dir() -> Path:
    return _known_folder("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", "Documents")


def videos_dir() -> Path:
    return _known_folder("{18989B1D-99B5-455B-841C-AB7C74E4DDFC}", "Videos")


def fallback_output_dir() -> Path:
    """원본 옆에 쓸 수 없을 때(읽기 전용 폴더 등) 결과를 두는 곳."""
    return Path.home() / "Documents" / APP_NAME
