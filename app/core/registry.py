"""도구 플러그인 로딩. app/tools/<tool_id>/ 폴더 하나가 도구 하나다."""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from . import files, paths

# 왼쪽 메뉴 순서 그대로
CATEGORIES = [
    {"id": "download", "name": "다운로드", "icon": "download"},
    {"id": "video", "name": "영상", "icon": "video"},
    {"id": "audio", "name": "오디오", "icon": "audio"},
    {"id": "document", "name": "문서 (PDF·한글)", "icon": "document"},
    {"id": "image", "name": "이미지·화면", "icon": "image"},
    {"id": "speech", "name": "음성·자막", "icon": "speech"},
    {"id": "files", "name": "파일 정리", "icon": "files"},
    {"id": "etc", "name": "기타", "icon": "etc"},
]
CATEGORY_IDS = [c["id"] for c in CATEGORIES]

REQUIRED = ("id", "name", "category", "inputs", "multi", "engines", "tier", "keywords")
# segments: 시간 구간 목록 [[시작초, 끝초], ...] (자르기처럼 도구 전용 화면에서 고름)
# pages: PDF 쪽 목록 [{"file", "page", "rotate"}, ...] (PDF 편집 화면에서 고름)
# image: 그림(data:image/png;base64,…), box: 쪽 위의 자리 {"x","y","w"}(0~1) — 서명 화면에서 고름
# rects: 그림 위의 사각형 목록 [{"x","y","w","h"}](0~1) — 모자이크할 곳
OPTION_TYPES = ("select", "number", "toggle", "text", "segments", "pages", "image", "box", "rects")


class ManifestError(Exception):
    pass


@dataclass
class Tool:
    manifest: dict[str, Any]
    folder: Path
    module: ModuleType | None = field(default=None, repr=False)

    @property
    def id(self) -> str:
        return self.manifest["id"]

    def load(self) -> ModuleType:
        """tool.py는 처음 실행할 때 불러온다(시작을 빠르게, 무거운 라이브러리는 필요할 때만)."""
        if self.module is None:
            name = f"mh_tool_{self.id}"
            spec = importlib.util.spec_from_file_location(name, self.folder / "tool.py")
            if spec is None or spec.loader is None:
                raise ManifestError(f"{self.id}: tool.py를 불러올 수 없음")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            if not callable(getattr(module, "run", None)):
                raise ManifestError(f"{self.id}: tool.py에 run(ctx, inputs, options)이 없음")
            self.module = module
        return self.module


def validate(manifest: dict[str, Any], folder: Path) -> None:
    missing = [k for k in REQUIRED if k not in manifest]
    if missing:
        raise ManifestError(f"{folder.name}: 빠진 항목 {missing}")
    if manifest["id"] != folder.name:
        raise ManifestError(f"{folder.name}: id({manifest['id']})가 폴더 이름과 다름")
    if manifest["category"] not in CATEGORY_IDS:
        raise ManifestError(f"{folder.name}: 모르는 카테고리 {manifest['category']}")
    if manifest["tier"] not in (0, 1, 2, 3):
        raise ManifestError(f"{folder.name}: tier는 0~3")
    if not isinstance(manifest["inputs"], list) or not isinstance(manifest["keywords"], list):
        raise ManifestError(f"{folder.name}: inputs와 keywords는 목록")
    for opt in manifest.get("options", []):
        if opt.get("type") not in OPTION_TYPES or "id" not in opt or "label" not in opt:
            raise ManifestError(f"{folder.name}: 옵션 형식이 잘못됨 {opt}")
        if opt["type"] == "select" and not opt.get("choices"):
            raise ManifestError(f"{folder.name}: select 옵션 {opt['id']}에 choices가 없음")
    if not (folder / "tool.py").is_file():
        raise ManifestError(f"{folder.name}: tool.py가 없음")


def _segments(value: Any) -> list[list[float]]:
    result = []
    for item in value if isinstance(value, list) else []:
        try:
            start, end = (item["start"], item["end"]) if isinstance(item, dict) else item
            start, end = round(max(0.0, float(start)), 3), round(float(end), 3)
        except (TypeError, ValueError, KeyError):
            continue
        if end > start:
            result.append([start, end])
    return sorted(result)


def _pages(value: Any) -> list[dict[str, int]]:
    result = []
    for item in value if isinstance(value, list) else []:
        try:
            f, p, r = int(item["file"]), int(item["page"]), int(item.get("rotate", 0))
        except (TypeError, ValueError, KeyError):
            continue
        if f >= 0 and p >= 0:
            result.append({"file": f, "page": p, "rotate": r % 360 // 90 * 90})
    return result


def _box(value: Any, default: Any) -> dict[str, float]:
    try:
        x, y, w = (min(1.0, max(0.0, float(value[k]))) for k in ("x", "y", "w"))
        return {"x": x, "y": y, "w": max(0.02, w)}
    except (TypeError, ValueError, KeyError):
        return dict(default or {"x": 0.6, "y": 0.8, "w": 0.25})


def _rects(value: Any) -> list[dict[str, float]]:
    result = []
    for r in value if isinstance(value, list) else []:
        try:
            x, y, w, h = (min(1.0, max(0.0, float(r[k]))) for k in ("x", "y", "w", "h"))
        except (TypeError, ValueError, KeyError):
            continue
        if w > 0.002 and h > 0.002:
            result.append({"x": x, "y": y, "w": min(w, 1 - x), "h": min(h, 1 - y)})
    return result[:200]


def normalize_options(manifest: dict[str, Any], options: dict[str, Any] | None) -> dict[str, Any]:
    """화면에서 온 옵션을 매니페스트 기준으로 정리한다. 빠진 값은 기본값, 범위 밖 숫자는 잘라 낸다."""
    options = options or {}
    result: dict[str, Any] = {}
    for opt in manifest.get("options", []):
        key, kind = opt["id"], opt["type"]
        value = options.get(key, opt.get("default"))
        if kind == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(opt.get("default", 0))
            if "min" in opt:
                value = max(float(opt["min"]), value)
            if "max" in opt:
                value = min(float(opt["max"]), value)
            if value.is_integer():
                value = int(value)
        elif kind == "toggle":
            value = bool(value)
        elif kind == "segments":
            value = _segments(value)
        elif kind == "pages":
            value = _pages(value)
        elif kind == "image":
            value = value if isinstance(value, str) and value.startswith("data:image/") and len(value) < 80_000_000 else ""  # 화면 캡처는 큼
        elif kind == "box":
            value = _box(value, opt.get("default"))
        elif kind == "rects":
            value = _rects(value)
        elif kind == "select":
            allowed = [c["value"] for c in opt["choices"]]
            if value not in allowed:
                value = opt.get("default", allowed[0])
        else:
            value = "" if value is None else str(value)
        result[key] = value
    return result


class Registry:
    def __init__(self, tools_dir: Path | None = None) -> None:
        self.tools_dir = tools_dir or paths.TOOLS_DIR
        self.tools: dict[str, Tool] = {}
        self.errors: list[str] = []
        self.reload()

    def reload(self) -> None:
        self.tools.clear()
        self.errors.clear()
        for folder in sorted(p for p in self.tools_dir.iterdir() if p.is_dir()):
            manifest_file = folder / "manifest.json"
            if not manifest_file.is_file():
                continue
            try:
                manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                validate(manifest, folder)
            except (ValueError, ManifestError) as exc:
                # 고장 난 도구 하나 때문에 앱 전체가 안 뜨면 안 된다
                self.errors.append(str(exc))
                continue
            manifest.setdefault("options", [])
            manifest.setdefault("batch", "each")
            manifest.setdefault("order", 100)
            manifest.setdefault("description", "")
            manifest.setdefault("output_task", manifest["name"])
            self.tools[manifest["id"]] = Tool(manifest, folder)

    def get(self, tool_id: str) -> Tool:
        return self.tools[tool_id]

    def manifests(self) -> list[dict[str, Any]]:
        return sorted(
            (t.manifest for t in self.tools.values()),
            key=lambda m: (CATEGORY_IDS.index(m["category"]), m["order"], m["name"]),
        )

    def recommend(self, inputs: list[str]) -> list[str]:
        """넣은 파일 전부를 받을 수 있는 도구. 여러 개를 넣었으면 multi 도구만."""
        if not inputs:
            return []
        result = []
        for m in self.manifests():
            if len(inputs) > 1 and not m["multi"]:
                continue
            if m["inputs"] and all(files.matches(p, m["inputs"]) for p in inputs):
                result.append(m["id"])
        # 정해 둔 도구일수록(1차 → 3차), 시험 도구는 맨 뒤
        tier_rank = lambda tid: (self.tools[tid].manifest["tier"] or 9)
        return sorted(result, key=tier_rank)
