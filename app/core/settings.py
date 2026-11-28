"""사용자 설정. %APPDATA%\\MiniHeaven\\settings.json 하나에 저장한다."""

from __future__ import annotations

import copy
import functools
import json
import os
import threading
from pathlib import Path
from typing import Any

from . import paths

THEME_MODES = ("light", "dark", "system")
ACCENTS = ("sky", "mint", "pink", "purple", "orange")
ACCENT_CHOICES = ("theme", *ACCENTS)  # theme: 고른 색 테마의 원래 강조색
OUTPUT_MODES = ("beside", "folder")
RECENT_MAX = 8

DEFAULTS: dict[str, Any] = {
    "theme": "system",
    "palette": "default",  # 색 테마(themes/palettes.json)
    "font": "pretendard",  # 글꼴 조합(themes/fonts.json)
    "accent": "theme",
    "character": True,
    "motion": True,
    "sound": False,
    "output_mode": "beside",
    "output_folder": "",
    "download_folder": "",  # 영상·음원 다운로드 저장 폴더(비면 다운로드 폴더)
    "favorites": [],
    "recents": [],
    "notices_seen": [],
    "capture_hotkey": False,
    "pet_count": 0,  # 캐릭터를 누른(쓰다듬은) 횟수
}


@functools.cache
def _known(kind: str) -> tuple[str, ...]:
    from . import assets

    return assets.theme_ids(kind)


_VALIDATORS = {
    "theme": lambda v: v in THEME_MODES,
    "palette": lambda v: v in _known("palettes"),
    "font": lambda v: v in _known("fonts"),
    "accent": lambda v: v in ACCENT_CHOICES,
    "character": lambda v: isinstance(v, bool),
    "motion": lambda v: isinstance(v, bool),
    "sound": lambda v: isinstance(v, bool),
    "output_mode": lambda v: v in OUTPUT_MODES,
    "output_folder": lambda v: isinstance(v, str),
    "download_folder": lambda v: isinstance(v, str),
    "favorites": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "recents": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "notices_seen": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "capture_hotkey": lambda v: isinstance(v, bool),
    "pet_count": lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 10**9,
}


class Settings:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or (paths.data_dir() / "settings.json")
        self._lock = threading.Lock()
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        data = copy.deepcopy(DEFAULTS)
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return data
        if isinstance(raw, dict):
            if "palette" not in raw and raw.get("accent") == "sky":
                # 색 테마가 생기기 전 기본값 '하늘'은 기본 테마의 원래 색과 같다: 테마 색을 따라가게
                raw["accent"] = "theme"
            for key, value in raw.items():
                # 모르는 값이나 잘못된 값은 버리고 기본값을 쓴다
                if key in _VALIDATORS and _VALIDATORS[key](value):
                    data[key] = value
        return data

    def _save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.file)

    def all(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def get(self, key: str) -> Any:
        with self._lock:
            return copy.deepcopy(self._data[key])

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key, value in patch.items():
                if key not in _VALIDATORS:
                    raise KeyError(f"unknown setting: {key}")
                if not _VALIDATORS[key](value):
                    raise ValueError(f"invalid value for {key}: {value!r}")
            self._data.update(copy.deepcopy(patch))
            self._save()
            return copy.deepcopy(self._data)

    def touch_recent(self, tool_id: str) -> None:
        with self._lock:
            recents = [t for t in self._data["recents"] if t != tool_id]
            self._data["recents"] = [tool_id, *recents][:RECENT_MAX]
            self._save()
