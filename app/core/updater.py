"""엔진 받기·업데이트. 각 프로젝트의 공식 GitHub 릴리스에서 받고, 체크섬이 있으면 확인한다.

앱 안의 "엔진 업데이트"는 자주 바뀌는 yt-dlp(유튜브 대응)와 Deno(yt-dlp가 쓰는 JS 실행기)만 바꾼다.
FFmpeg·7-Zip·Ghostscript는 설치 파일에 들어가므로 앱 업데이트 때 함께 바뀐다.
처음 받기는 scripts/fetch_engines.py 가 같은 함수를 쓴다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import engines, paths

UA = "mini-heaven-updater"
Progress = Callable[[int, int], None]


class UpdateError(Exception):
    """code: ko.json 의 update.error.<code>"""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


# ---------- 받기 도우미 ----------

def _open(url: str, accept_json: bool = False):
    headers = {"User-Agent": UA}
    if accept_json:
        headers["Accept"] = "application/vnd.github+json"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)


def latest(repo: str) -> dict:
    try:
        with _open(f"https://api.github.com/repos/{repo}/releases/latest", accept_json=True) as r:
            return json.load(r)
    except OSError as exc:
        raise UpdateError("network", str(exc)) from exc


def asset(release: dict, pattern: str) -> dict:
    for a in release.get("assets", []):
        if re.fullmatch(pattern, a["name"]):
            return a
    raise UpdateError("no_asset", f"{release.get('html_url')}: {pattern}")


def download(url: str, dest: Path, on_progress: Progress | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _open(url) as r, open(dest, "wb") as fh:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while chunk := r.read(1 << 20):
                fh.write(chunk)
                got += len(chunk)
                if on_progress:
                    on_progress(got, total)
    except OSError as exc:
        raise UpdateError("network", str(exc)) from exc
    return dest


def fetch_text(url: str) -> str:
    try:
        with _open(url) as r:
            return r.read().decode("utf-8", "replace")
    except OSError as exc:
        raise UpdateError("network", str(exc)) from exc


def sha256(file: Path) -> str:
    h = hashlib.sha256()
    with open(file, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_hash(sums_text: str, name: str) -> str | None:
    """`해시  파일이름` 목록(sha256sum)과 PowerShell Get-FileHash 형식(Hash : ... / Path : ...\\파일이름)을 읽는다."""
    for line in sums_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    m = re.search(r"Hash\s*:\s*([0-9a-fA-F]{64})", sums_text)
    p = re.search(r"Path\s*:\s*(.+)", sums_text)
    if m and p and p.group(1).strip().replace("\\", "/").endswith("/" + name):
        return m.group(1).lower()
    return None


def verify(file: Path, sums_text: str, name: str | None = None) -> None:
    want = expected_hash(sums_text, name or file.name)
    if want is None:
        raise UpdateError("no_checksum", file.name)
    if want != sha256(file):
        raise UpdateError("bad_checksum", file.name)


def _version_tuple(text: str | None) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", text or ""))


def is_newer(latest_version: str, current: str | None) -> bool:
    return current is None or _version_tuple(latest_version) > _version_tuple(current)


# ---------- 엔진별: yt-dlp, Deno ----------

def ytdlp_release() -> dict:
    rel = latest("yt-dlp/yt-dlp")
    return {
        "version": rel["tag_name"],
        "url": asset(rel, r"yt-dlp\.exe")["browser_download_url"],
        "sums": asset(rel, r"SHA2-256SUMS")["browser_download_url"],
        "name": "yt-dlp.exe",
    }


def deno_release() -> dict:
    rel = latest("denoland/deno")
    z = asset(rel, r"deno-x86_64-pc-windows-msvc\.zip")
    sums = [a for a in rel["assets"] if a["name"] == z["name"] + ".sha256sum"]
    return {
        "version": rel["tag_name"].lstrip("v"),
        "url": z["browser_download_url"],
        "sums": sums[0]["browser_download_url"] if sums else None,
        "name": z["name"],
    }


def _replace_file(new: Path, target: Path) -> None:
    """실행 중이 아닌 엔진 파일을 한 번에 바꾼다(반쯤 바뀐 상태가 남지 않게)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".new")
    shutil.copy2(new, tmp)
    os.replace(tmp, target)


def install_ytdlp(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="mh-update-") as tmp:
        exe = download(release["url"], Path(tmp) / "yt-dlp.exe", on_progress)
        verify(exe, fetch_text(release["sums"]))
        _replace_file(exe, engines_dir / "yt-dlp" / "yt-dlp.exe")


def install_deno(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="mh-update-") as tmp:
        z = download(release["url"], Path(tmp) / release["name"], on_progress)
        if release["sums"]:
            verify(z, fetch_text(release["sums"]), release["name"])
        with zipfile.ZipFile(z) as zf:
            zf.extract("deno.exe", tmp)
        _replace_file(Path(tmp) / "deno.exe", engines_dir / "deno" / "deno.exe")


UPDATABLE = {
    "yt-dlp": (ytdlp_release, install_ytdlp),
    "deno": (deno_release, install_deno),
}

_lock = threading.Lock()


def engine_status() -> list[dict]:
    return engines.status()


def update_engines(on_progress: Callable[[str, int, int], None] | None = None) -> dict:
    """yt-dlp와 Deno를 최신으로. 결과: {"ok", "updated": [{id, from, to}], "current": [...], "code"?}"""
    if not _lock.acquire(blocking=False):
        return {"ok": False, "code": "busy", "updated": [], "current": []}
    try:
        folder = paths.engines_dir()
        updated, current = [], []
        for engine_id, (release_fn, install_fn) in UPDATABLE.items():
            release = release_fn()
            before = engines.version(engine_id)
            if not is_newer(release["version"], before):
                current.append({"id": engine_id, "version": before})
                continue
            progress = (lambda got, total, e=engine_id: on_progress(e, got, total)) if on_progress else None
            install_fn(release, folder, progress)
            updated.append({"id": engine_id, "from": before, "to": engines.version(engine_id) or release["version"]})
        return {"ok": True, "updated": updated, "current": current}
    except UpdateError as exc:
        return {"ok": False, "code": exc.code, "detail": exc.detail, "updated": [], "current": []}
    except OSError as exc:  # 파일을 바꿀 수 없음(다른 작업이 엔진을 쓰는 중 등)
        return {"ok": False, "code": "write", "detail": str(exc), "updated": [], "current": []}
    finally:
        _lock.release()


# ---------- 처음 쓸 때 받는 문서 엔진: Java, LibreOffice, H2Orestart ----------
# 받는 순서가 중요하다: H2Orestart는 LibreOffice에 넣는 확장이고, 넣을 때 Java가 필요하다.
ON_DEMAND = ("java", "libreoffice", "h2orestart", "model_isnet", "model_whisper", "model_mdx", "model_rvc",
             "model_supertonic", "model_spellfix", "model_diarize")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def java_release() -> dict:
    try:
        with _open("https://api.adoptium.net/v3/assets/latest/21/hotspot?architecture=x64&image_type=jre&os=windows&vendor=eclipse") as r:
            data = json.load(r)
    except OSError as exc:
        raise UpdateError("network", str(exc)) from exc
    pkg = next(a["binary"]["package"] for a in data if a["binary"]["package"]["name"].endswith(".zip"))
    return {"version": data[0]["version"]["openjdk_version"], "url": pkg["link"], "sha256": pkg["checksum"], "name": pkg["name"]}


def install_java(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="mh-java-") as tmp:
        z = download(release["url"], Path(tmp) / release["name"], on_progress)
        if sha256(z) != release["sha256"].lower():
            raise UpdateError("bad_checksum", release["name"])
        with zipfile.ZipFile(z) as zf:
            zf.extractall(Path(tmp) / "x")
        [top] = [p for p in (Path(tmp) / "x").iterdir() if p.is_dir()]
        _swap_dir(top, engines_dir / "java")
    engines.record_version("java", release["version"])


LO_BASE = "https://download.documentfoundation.org/libreoffice/stable/"


def libreoffice_release() -> dict:
    listing = fetch_text(LO_BASE)
    versions = sorted(set(re.findall(r'href="(\d+\.\d+\.\d+)/"', listing)), key=_version_tuple)
    if not versions:
        raise UpdateError("no_asset", LO_BASE)
    v = versions[-1]
    name = f"LibreOffice_{v}_Win_x86-64.msi"
    url = f"{LO_BASE}{v}/win/x86_64/{name}"
    return {"version": v, "url": url, "sums": url + ".sha256", "name": name}


def _short_path(path: Path) -> str:
    from .files import short_path

    return short_path(path)


def install_libreoffice(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    """MSI를 '관리 설치(/a)'로 풀기만 한다. 윈도우에 설치되지 않고 관리자 권한도 필요 없다.

    받은 MSI는 engines/.downloads 에 두었다가 성공하면 지운다(중간에 실패해도 다시 받지 않게)."""
    cache = engines_dir / ".downloads"
    cache.mkdir(parents=True, exist_ok=True)
    msi = cache / release["name"]
    sums = fetch_text(release["sums"])
    if not (msi.is_file() and expected_hash(sums, release["name"]) == sha256(msi)):
        download(release["url"], msi, on_progress)
        verify(msi, sums, release["name"])
    with tempfile.TemporaryDirectory(prefix="mh-lo-", dir=engines_dir) as tmp:
        target = Path(tmp) / "x"
        target.mkdir()
        try:
            out = subprocess.run(
                ["msiexec", "/a", _short_path(msi), "/qn", f"TARGETDIR={_short_path(target)}"],
                capture_output=True, creationflags=_NO_WINDOW, timeout=1800,
            )
        except subprocess.TimeoutExpired as exc:
            raise UpdateError("install", "msiexec timeout") from exc
        soffice = next(target.rglob("soffice.com"), None)
        if out.returncode != 0 or soffice is None:
            raise UpdateError("install", f"msiexec {out.returncode}")
        copy_vc_runtime(soffice.parent)
        _swap_dir(soffice.parent.parent, engines_dir / "libreoffice")
    msi.unlink(missing_ok=True)
    engines.record_version("libreoffice", release["version"])


def h2orestart_release() -> dict:
    rel = latest("ebandal/H2Orestart")
    oxt = asset(rel, r"H2Orestart.*\.oxt")
    return {"version": rel["tag_name"].lstrip("v"), "url": oxt["browser_download_url"], "name": oxt["name"]}


def install_h2orestart(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    """LibreOffice에 HWP·HWPX 가져오기 확장을 넣는다(LibreOffice 폴더 안에만, 사용자 프로필은 건드리지 않음)."""
    from . import office

    target = engines_dir / "h2orestart" / "H2Orestart.oxt"
    with tempfile.TemporaryDirectory(prefix="mh-h2o-") as tmp:
        oxt = download(release["url"], Path(tmp) / "H2Orestart.oxt", on_progress)
        if not zipfile.is_zipfile(oxt):
            raise UpdateError("bad_checksum", release["name"])
        office.install_extension(oxt)
        _replace_file(oxt, target)
    engines.record_version("h2orestart", release["version"])


VC_RUNTIME = ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll")


def vc_runtime_dir() -> Path:
    """VC++ 런타임 DLL이 있는 곳: 설치본에 넣어 둔 것, 없으면(개발 PC) 윈도우 System32."""
    bundled = paths.VENDOR_DIR / "vcruntime"
    return bundled if (bundled / "vcruntime140.dll").is_file() else Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"


def copy_vc_runtime(folder: Path) -> None:
    """MSI를 풀기만 하면 VC++ 런타임이 깔리지 않으므로, 프로그램 옆에 함께 둔다(앱 폴더 배포)."""
    src = vc_runtime_dir()
    for name in VC_RUNTIME:
        if (src / name).is_file() and not (folder / name).exists():
            shutil.copy2(src / name, folder / name)


def _swap_dir(new: Path, target: Path) -> None:
    old = target.with_name(target.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if target.exists():
        os.replace(target, old)
    shutil.move(str(new), str(target))
    shutil.rmtree(old, ignore_errors=True)


# IS-Net(DIS, Apache-2.0) 일반용 배경 분리 모델. rembg 프로젝트(MIT)가 배포하는 ONNX 파일과 그 코드에 적힌 MD5.
ISNET = {
    "version": "isnet-general-use",
    "url": "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
    "md5": "fc16ebd8b0c10d971d3513d564d01e29",
    "name": "isnet-general-use.onnx",
}


def isnet_release() -> dict:
    return dict(ISNET)


# 보컬 분리: Ultimate Vocal Remover(MIT) 공개 모델 저장소의 MDX-Net 'Inst HQ 3'(반주가 주 출력).
# 설정값(n_fft 6144, dim_f 3072, dim_t 256, compensate 1.022)은 UVR model_data.json 에서 이 파일의 해시로 찾은 것.
MDX = {
    "engine": "model_mdx",
    "version": "UVR-MDX-NET-Inst_HQ_3",
    "url": "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_3.onnx",
    "sha256": "317554b07fe1ea5279a77f2b1520a41ea4b93432560c4ffd08792c30fddf9adc",
    "name": "UVR-MDX-NET-Inst_HQ_3.onnx",
}


def mdx_release() -> dict:
    return dict(MDX)


def install_model(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    target = engines_dir / "models" / release["name"]
    part = target.with_name(target.name + ".part")
    download(release["url"], part, on_progress)
    algo = "sha256" if "sha256" in release else "md5"
    h = hashlib.new(algo)
    with open(part, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != release[algo]:
        part.unlink(missing_ok=True)
        raise UpdateError("bad_checksum", release["name"])
    os.replace(part, target)
    engines.record_version(release.get("engine", "model_isnet"), release["version"])


# Whisper small(OpenAI, MIT)을 CTranslate2로 바꾼 것(Systran/faster-whisper-small, MIT). 커밋을 정해 둔다.
WHISPER = {
    "version": "faster-whisper-small@536b066",
    "base": "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/",
    "files": ["config.json", "tokenizer.json", "vocabulary.txt", "model.bin"],
    "sha256": {"model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"},
    "name": "faster-whisper-small",
}


def whisper_release() -> dict:
    return dict(WHISPER, url=WHISPER["base"] + "model.bin")


def install_whisper(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    folder = engines_dir / "models" / "whisper-small"
    part = folder.with_name("whisper-small.part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    for name in release["files"]:
        target = part / name
        download(release["base"] + name, target, on_progress if name == "model.bin" else None)
        want = release["sha256"].get(name)
        if want and sha256(target) != want:
            shutil.rmtree(part, ignore_errors=True)
            raise UpdateError("bad_checksum", name)
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(part, folder)
    engines.record_version("model_whisper", release["version"])


# 보이스 모델(RVC)용 공식 부품: RVC 프로젝트(lj1995/VoiceConversionWebUI, MIT). 커밋을 정해 둔다.
# hubert_base(ContentVec, MIT)는 PyTorch 형식이라 core/voice 의 제한된 읽기로 열어 vendor/rvc 틀에 채운다.
RVC_PARTS = {
    "version": "VoiceConversionWebUI@e6d0c1a",
    "base": "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/e6d0c1a17da07c33557852f9dfa2bd44cc75737d/",
    "files": [("hubert_base/pytorch_model.bin", "hubert_base.bin", "cc8c20f4b90a520757260197a3ff2505705a7adbd20ad9eeaa4e1a9b38442ef5"),
              ("rmvpe.onnx", "rmvpe.onnx", "5370e71ac80af8b4b7c793d27efd51fd8bf962de3a7ede0766dac0befa3660fd")],
}


def rvc_release() -> dict:
    return dict(RVC_PARTS, url=RVC_PARTS["base"] + "rmvpe.onnx")


def install_rvc(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    """두 파일을 받아 확인한 뒤 한꺼번에 들여놓는다(rmvpe.onnx 가 있으면 다 받은 것)."""
    folder = engines_dir / "models" / "rvc"
    part = folder.with_name("rvc.part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    for remote, name, want in release["files"]:
        target = part / name
        download(release["base"] + remote, target, on_progress)
        if sha256(target) != want:
            shutil.rmtree(part, ignore_errors=True)
            raise UpdateError("bad_checksum", name)
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(part, folder)
    engines.record_version("model_rvc", release["version"])


# 자연스러운 한국어 목소리: Supertonic 3 (Supertone, 모델 BigScience OpenRAIL-M). 커밋을 정해 둔다.
_ST_VOICES = ("F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5")
SUPERTONIC = {
    "version": "supertonic-3@3cadd1e",
    "base": "https://huggingface.co/Supertone/supertonic-3/resolve/3cadd1ee6394adea1bd021217a0e650ede09a323/",
    "files": {
        "onnx/duration_predictor.onnx": "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db",
        "onnx/text_encoder.onnx": "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff",
        "onnx/vector_estimator.onnx": "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c",
        "onnx/tts.json": None,
        "onnx/unicode_indexer.json": None,
        "LICENSE": None,
        **{f"voice_styles/{v}.json": None for v in _ST_VOICES},
        # 맨 마지막: 이것이 있으면 다 받은 것(engines 가 이 파일로 설치 여부를 본다)
        "onnx/vocoder.onnx": "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba",
    },
}


def supertonic_release() -> dict:
    return dict(SUPERTONIC, url=SUPERTONIC["base"] + "onnx/vocoder.onnx")


def install_supertonic(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    _install_folder(release, engines_dir / "models" / "supertonic", "model_supertonic", on_progress)


# 맞춤법 교정: neospike-ko-gec (skywood, Apache-2.0). 커밋을 정해 둔다. 모델 구조 틀은 vendor/spellfix 에 들어 있다.
SPELLFIX = {
    "version": "neospike-ko-gec@18ebdc7",
    "base": "https://huggingface.co/skywood/neospike-ko-gec/resolve/18ebdc78e3ebd2ff10714f88573ff765f45079e8/",
    "files": {
        "LICENSE": "0e785caa2ea0dfa16f2f07b2c91cdc6a908de3b87ddfbd55c91b404d7a2a12e8",
        "NOTICE": "e8eeaaea5397847911c22239106ef1c0c8e507719bf7ee32c00dbdd327ada140",
        "check_patterns.tsv": "164ba8552b7c48042e3a761961334c59bcdff26f21e8ee93e111a23cda8716a1",
        # 맨 마지막: 이것이 있으면 다 받은 것
        "neospike-ko-gec-f16.safetensors": "d044f4cc3f6107fdb275ad01cd0ee2ca80b21849b98569462f564e1adfebfbcc",
    },
}


def spellfix_release() -> dict:
    return dict(SPELLFIX, url=SPELLFIX["base"] + "neospike-ko-gec-f16.safetensors")


def install_spellfix(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    _install_folder(release, engines_dir / "models" / "spellfix", "model_spellfix", on_progress)


# 말한 사람 나누기: pyannote segmentation-3.0(MIT, sherpa-onnx ONNX 판) + 3D-Speaker ERes2Net base(Apache-2.0). 커밋을 정해 둔다.
_SEG = "https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/9403a6902bb58e3d5ae8c7e77c3422de279db2e0/"
_EMB = "https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/a8055d6daef723a6a4ecf4de233708575bf4994f/"
DIARIZE = {
    "version": "pyannote-seg-3.0@9403a69+eres2net-base@a8055d6",
    "files": [  # (받을 주소, 저장 이름, SHA-256) — 마지막 것이 있으면 다 받은 것
        (_SEG + "LICENSE", "LICENSE-pyannote.txt", "14d7016ad68e7394d6e6b78d96cc2ae431c905287b89674cfdf021e79e62b8ba"),
        (_SEG + "model.onnx", "segmentation.onnx", "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"),
        (_EMB + "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx", "embedding.onnx",
         "f1ee61be04000b50392a63442e5dd9feaea7e81dddd494d3647cf1c3d88a1498"),
    ],
}


def diarize_release() -> dict:
    return dict(DIARIZE, url=DIARIZE["files"][-1][0])


def install_diarize(release: dict, engines_dir: Path, on_progress: Progress | None = None) -> None:
    folder = engines_dir / "models" / "diarize"
    part = folder.with_name("diarize.part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    for url, name, want in release["files"]:
        target = part / name
        download(url, target, on_progress if name.endswith(".onnx") else None)
        if sha256(target) != want:
            shutil.rmtree(part, ignore_errors=True)
            raise UpdateError("bad_checksum", name)
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(part, folder)
    engines.record_version("model_diarize", release["version"])


def _install_folder(release: dict, folder: Path, engine_id: str, on_progress: Progress | None = None) -> None:
    """여러 파일로 된 모델: 옆 .part 폴더에 모두 받아 확인한 뒤 한꺼번에 바꿔 넣는다."""
    part = folder.with_name(folder.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    for name, want in release["files"].items():
        target = part / name
        big = name.endswith((".onnx", ".safetensors"))
        download(release["base"] + name, target, on_progress if big else None)
        if want and sha256(target) != want:
            shutil.rmtree(part, ignore_errors=True)
            raise UpdateError("bad_checksum", name)
        if name.endswith(".json"):
            json.loads(target.read_text(encoding="utf-8"))  # 깨진 파일이면 여기서 멈춘다
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(part, folder)
    engines.record_version(engine_id, release["version"])


def _model_root(path: Path) -> Path:
    """모델의 맨 위: 폴더로 된 모델은 models/ 바로 아래 폴더, 한 파일짜리는 그 파일"""
    models = paths.engines_dir() / "models"
    try:
        rel = path.resolve().relative_to(models.resolve())
    except ValueError:
        return path
    return models / rel.parts[0]


def _multi_file(path: Path) -> bool:
    """여러 파일로 된 모델(폴더째 다룸)"""
    return _model_root(path).is_dir()


def models_status() -> list[dict]:
    """설정의 'AI 모델': 받은 모델과 크기."""
    result = []
    for e in engines.ENGINES.values():
        if not e.id.startswith("model_"):
            continue
        path = engines.find(e.id)
        if path and _multi_file(path):
            size = sum(f.stat().st_size for f in _model_root(path).rglob("*") if f.is_file())
        else:
            size = path.stat().st_size if path else e.size_mb * 2**20
        result.append({"id": e.id, "name": e.name, "installed": path is not None, "size_mb": round(size / 2**20)})
    return result


def delete_model(model_id: str) -> bool:
    if not model_id.startswith("model_") or model_id not in engines.ENGINES:
        return False
    path = engines.find(model_id)
    if path is None:
        return False
    if _multi_file(path):  # 여러 파일로 된 모델은 폴더째
        shutil.rmtree(_model_root(path))
    else:
        path.unlink()
    return True


ON_DEMAND_STEPS = {
    "java": (java_release, install_java),
    "libreoffice": (libreoffice_release, install_libreoffice),
    "h2orestart": (h2orestart_release, install_h2orestart),
    "model_isnet": (isnet_release, install_model),
    "model_whisper": (whisper_release, install_whisper),
    "model_mdx": (mdx_release, install_model),
    "model_rvc": (rvc_release, install_rvc),
    "model_supertonic": (supertonic_release, install_supertonic),
    "model_spellfix": (spellfix_release, install_spellfix),
    "model_diarize": (diarize_release, install_diarize),
}


def missing(ids) -> list[dict]:
    """아직 없는 문서 엔진(받는 순서대로). LibreOffice를 새로 받으면 H2Orestart 확장도 다시 넣는다."""
    lo_missing = engines.find("libreoffice") is None
    wanted = [
        e for e in ON_DEMAND
        if e in ids and (engines.find(e) is None or (e == "h2orestart" and lo_missing))
    ]
    return [{"id": e, "name": engines.ENGINES[e].name, "size_mb": engines.ENGINES[e].size_mb} for e in wanted]


def install_on_demand(ids, on_progress: Callable[[str, int, int], None] | None = None) -> dict:
    if not _lock.acquire(blocking=False):
        return {"ok": False, "code": "busy", "installed": []}
    installed = []
    try:
        folder = paths.engines_dir()
        for item in missing(ids):
            engine_id = item["id"]
            release_fn, install_fn = ON_DEMAND_STEPS[engine_id]
            release = release_fn()
            progress = (lambda got, total, e=engine_id: on_progress(e, got, total)) if on_progress else None
            install_fn(release, folder, progress)
            installed.append({"id": engine_id, "version": release["version"]})
        return {"ok": True, "installed": installed}
    except UpdateError as exc:
        return {"ok": False, "code": exc.code, "detail": exc.detail, "installed": installed}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "code": "write", "detail": str(exc), "installed": installed}
    finally:
        _lock.release()
