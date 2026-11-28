"""보이스 모델 보관함: %APPDATA%\\MiniHeaven\\voice-models 에 사용자가 넣은 RVC 모델(.pth)을 복사해 둔다.

넣을 때 core/voice 의 제한된 읽기로 열어 보고(코드 실행 없음), 앱이 돌릴 수 있는 구조인지 확인한 뒤에만 들여놓는다.
.index(학습한 목소리의 발음 특징, faiss 형식)가 함께 있으면 벡터만 꺼내 <이름>.index.npy(16비트)로 둔다.
- .zip: 안의 .pth 하나와 (있으면) .index 하나
- .pth: 같은 폴더에 같은 이름(또는 하나뿐인) .index 가 있으면 함께
- .index: 이미 넣은 같은 이름의 모델(또는 모델이 하나뿐이면 그 모델)에 붙인다
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import numpy as np

from . import paths, voice

MAX_BYTES = 600 * 1024 * 1024


def folder() -> Path:
    d = paths.data_dir() / "voice-models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .") or "voice"


def _bank_path(name: str) -> Path:
    return folder() / f"{_safe_name(name)}.index.npy"


def listing() -> list[dict]:
    out = []
    for p in sorted(folder().glob("*.pth"), key=lambda x: x.stem.lower()):
        out.append({"name": p.stem, "path": str(p), "size_mb": round(p.stat().st_size / 2**20),
                    "has_index": _bank_path(p.stem).is_file()})
    return out


def _save_index(name: str, index_bytes: bytes) -> dict | None:
    """인덱스를 읽어 벡터를 저장. 실패하면 오류 사전"""
    tmp = folder() / f"{_safe_name(name)}.index.part"
    tmp.write_bytes(index_bytes)
    try:
        vecs = voice.read_faiss_ivfflat(tmp)
    except voice.BadModel as exc:
        return {"error": exc.code, "detail": exc.detail}
    finally:
        tmp.unlink(missing_ok=True)
    if vecs.shape[1] != 768:
        return {"error": "index_unsupported", "detail": f"차원 {vecs.shape[1]}"}
    out = _bank_path(name)
    part = out.with_suffix(".part.npy")
    np.save(part, vecs.astype(np.float16), allow_pickle=False)
    part.replace(out)
    return None


def _pick_index(names: list[str], stem: str) -> str | None:
    idx = [n for n in names if n.lower().endswith(".index")]
    same = [n for n in idx if Path(n).stem.lower() == stem.lower()]
    return (same or (idx if len(idx) == 1 else []) or [None])[0]


def add(source: str) -> dict:
    """모델(이나 인덱스)을 들여놓는다. 성공: {"name", "has_index", "index_added"?}, 실패: {"error": 코드}"""
    src = Path(source)
    if not src.is_file() or src.stat().st_size > MAX_BYTES:
        return {"error": "model_not_rvc"}
    suffix = src.suffix.lower()
    index_bytes: bytes | None = None
    if suffix == ".index":
        return _attach_index(src)
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(src) as z:
                names = [n for n in z.namelist() if not n.endswith("/")]
                pths = [n for n in names if n.lower().endswith(".pth")]
                if len(pths) != 1:
                    return {"error": "model_zip_pth"}
                if z.getinfo(pths[0]).file_size > MAX_BYTES:
                    return {"error": "model_not_rvc"}
                data = z.read(pths[0])
                name = Path(pths[0]).stem
                idx = _pick_index(names, name)
                if idx and z.getinfo(idx).file_size <= MAX_BYTES:
                    index_bytes = z.read(idx)
        except zipfile.BadZipFile:
            return {"error": "model_not_rvc"}
    elif suffix == ".pth":
        data = src.read_bytes()
        name = src.stem
        idx = _pick_index([p.name for p in src.parent.glob("*.index")], name)
        if idx and (src.parent / idx).stat().st_size <= MAX_BYTES:
            index_bytes = (src.parent / idx).read_bytes()
    else:
        return {"error": "model_not_rvc"}
    target = folder() / f"{_safe_name(name)}.pth"
    if target.exists():
        # 이미 넣은 모델: 인덱스만 없으면 붙여 준다(예전 버전에서 넣은 모델)
        if index_bytes and not _bank_path(target.stem).is_file():
            err = _save_index(target.stem, index_bytes)
            return err or {"name": target.stem, "has_index": True, "index_added": True}
        return {"error": "model_exists", "name": target.stem}
    part = target.with_suffix(".pth.part")
    part.write_bytes(data)
    try:
        voice.load_model(part)  # 제한된 읽기 + 구조 확인(틀과 모양이 맞는지)
    except voice.BadModel as exc:
        part.unlink(missing_ok=True)
        return {"error": exc.code, "detail": exc.detail}
    part.replace(target)
    result = {"name": target.stem, "has_index": False}
    if index_bytes:
        err = _save_index(target.stem, index_bytes)
        result["has_index"] = err is None
        if err:
            result["index_error"] = err["error"]
    return result


def _attach_index(src: Path) -> dict:
    models = listing()
    same = [m for m in models if m["name"].lower() == src.stem.lower()]
    target = same[0] if same else (models[0] if len(models) == 1 else None)
    if target is None:
        return {"error": "index_no_model"}
    err = _save_index(target["name"], src.read_bytes())
    return err or {"name": target["name"], "has_index": True, "index_added": True}


def remove(name: str) -> bool:
    p = folder() / f"{_safe_name(name)}.pth"
    if p.is_file() and p.parent == folder():
        p.unlink()
        _bank_path(name).unlink(missing_ok=True)
        return True
    return False


def path_of(name: str) -> Path | None:
    if not name:
        return None
    p = folder() / f"{_safe_name(name)}.pth"
    return p if p.is_file() else None


def bank_of(name: str) -> np.ndarray | None:
    p = _bank_path(name)
    return voice.load_bank(p) if name and p.is_file() else None
