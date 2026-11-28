"""외부 엔진을 engines/ 폴더에 받는다 (git에는 넣지 않음).

    python scripts/fetch_engines.py                 # 모두 받기 (이미 있으면 건너뜀)
    python scripts/fetch_engines.py --only ffmpeg   # 하나만
    python scripts/fetch_engines.py --force         # 다시 받기
    python scripts/fetch_engines.py --check         # 받지 않고 최신 주소만 확인

받는 곳(모두 각 프로젝트의 공식 GitHub 릴리스):
    ffmpeg       BtbN/FFmpeg-Builds  최신 정식 버전 win64 GPL shared 빌드 (ffmpeg, ffprobe + DLL)
    yt-dlp       yt-dlp/yt-dlp       yt-dlp.exe
    deno         denoland/deno       deno.exe (yt-dlp가 유튜브 JS 처리에 씀)
    7zip         ip7z/7zip           공식 설치 파일을 7zr.exe로 풀어 7z.exe + 7z.dll
    ghostscript  ArtifexSoftware/ghostpdl-downloads  설치 파일을 7za로 풀어서 사용

체크섬을 함께 내놓는 곳(FFmpeg, yt-dlp, Deno)은 SHA-256을 확인한다.
받기·확인 함수는 앱의 "엔진 업데이트"와 같은 app/core/updater.py 를 쓴다.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core import engines as engine_registry  # noqa: E402
from app.core import paths, updater  # noqa: E402
from app.core.updater import asset, download, fetch_text, latest, verify  # noqa: E402


def show(got: int, total: int) -> None:
    if total:
        print(f"\r  {got * 100 // total}% ({got >> 20}/{total >> 20} MB)", end="", flush=True)


def replace_dir(src: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.move(str(src), str(dest))


# ---------- 엔진별 ----------

def plan_ffmpeg() -> dict:
    rel = latest("BtbN/FFmpeg-Builds")
    # shared: ffmpeg·ffprobe가 같은 DLL을 함께 써서 정적 빌드(두 개 합쳐 300MB 넘음)보다 훨씬 작다
    zips = [a for a in rel["assets"] if re.fullmatch(r"ffmpeg-n(\d+)\.(\d+)-latest-win64-gpl-shared-\1\.\2\.zip", a["name"])]
    if not zips:
        raise SystemExit("FFmpeg 정식 버전 빌드를 찾지 못했어요")
    best = max(zips, key=lambda a: tuple(int(x) for x in re.findall(r"n(\d+)\.(\d+)", a["name"])[0]))
    return {"url": best["browser_download_url"], "name": best["name"], "sums": asset(rel, r"checksums\.sha256")["browser_download_url"]}


def install_ffmpeg(plan: dict, work: Path, engines: Path) -> None:
    z = download(plan["url"], work / plan["name"], show)
    print()
    verify(z, fetch_text(plan["sums"]))
    with zipfile.ZipFile(z) as zf:
        zf.extractall(work / "ffmpeg")
    [top] = [p for p in (work / "ffmpeg").iterdir() if p.is_dir()]
    replace_dir(top, engines / "ffmpeg")


def plan_7zip() -> dict:
    rel = latest("ip7z/7zip")
    inst = asset(rel, r"7z\d+-x64\.exe")
    return {"url": inst["browser_download_url"], "name": inst["name"],
            "zr": asset(rel, r"7zr\.exe")["browser_download_url"], "version": rel["tag_name"]}


def install_7zip(plan: dict, work: Path, engines: Path) -> None:
    """7-Zip 공식 설치 파일(7z SFX)을 7zr.exe로 풀어 전체판 7z.exe + 7z.dll을 꺼낸다(RAR·NSIS 등도 풀 수 있음)."""
    zr = download(plan["zr"], work / "7zr.exe")
    inst = download(plan["url"], work / plan["name"], show)
    print()
    out = work / "7zip"
    subprocess.run([str(zr), "x", str(inst), f"-o{out}", "-y"], check=True, stdout=subprocess.DEVNULL)
    target = engines / "7zip"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name in ("7z.exe", "7z.dll", "License.txt", "readme.txt"):
        if (out / name).exists():
            shutil.copy2(out / name, target / name)


def plan_ghostscript() -> dict:
    rel = latest("ArtifexSoftware/ghostpdl-downloads")
    exe = asset(rel, r"gs\d+w64\.exe")
    return {"url": exe["browser_download_url"], "name": exe["name"], "version": rel["tag_name"]}


def install_ghostscript(plan: dict, work: Path, engines: Path) -> None:
    seven = engines / "7zip" / "7z.exe"
    if not seven.exists():
        raise SystemExit("Ghostscript를 풀려면 7-Zip이 먼저 있어야 해요 (--only 7zip,ghostscript)")
    installer = download(plan["url"], work / plan["name"], show)
    print()
    out = work / "gs"
    subprocess.run([str(seven), "x", str(installer), f"-o{out}", "-y"], check=True, stdout=subprocess.DEVNULL)
    found = next(out.rglob("gswin64c.exe"), None)
    if found is None:
        raise SystemExit("Ghostscript 설치 파일 안에서 gswin64c.exe를 찾지 못했어요")
    root = found.parent.parent
    # 실행에 필요 없는 것(설명서·예제·설치 도구)은 뺀다
    for junk in ("$PLUGINSDIR", "doc", "examples", "uninstgs.exe.nsis", "vcredist_x64.exe"):
        path = root / junk
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    replace_dir(root, engines / "ghostscript")


def _from_updater(release_fn, install_fn):
    def plan() -> dict:
        return release_fn()

    def install(plan: dict, work: Path, engines: Path) -> None:
        install_fn(plan, engines, show)
        print()

    return plan, install


ORDER = ["ffmpeg", "yt-dlp", "deno", "7zip", "ghostscript"]
STEPS = {
    "ffmpeg": (plan_ffmpeg, install_ffmpeg),
    "yt-dlp": _from_updater(updater.ytdlp_release, updater.install_ytdlp),
    "deno": _from_updater(updater.deno_release, updater.install_deno),
    "7zip": (plan_7zip, install_7zip),
    "ghostscript": (plan_ghostscript, install_ghostscript),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="쉼표로 구분: " + ",".join(ORDER))
    parser.add_argument("--force", action="store_true", help="이미 있어도 다시 받기")
    parser.add_argument("--check", action="store_true", help="받지 않고 최신 파일 주소만 보여 주기")
    args = parser.parse_args()

    wanted = ORDER if not args.only else [x.strip() for x in args.only.split(",")]
    unknown = [x for x in wanted if x not in STEPS]
    if unknown:
        raise SystemExit(f"모르는 엔진: {unknown}")

    engines = paths.engines_dir()
    engines.mkdir(parents=True, exist_ok=True)
    record_file = engines / "versions.json"
    record = json.loads(record_file.read_text(encoding="utf-8")) if record_file.exists() else {}

    for name in wanted:
        exe_ids = [e for e in engine_registry.ENGINES.values() if e.exe.split("/")[0] == name]
        installed = bool(exe_ids) and all((engines / e.exe).exists() for e in exe_ids)
        if installed and not args.force and not args.check:
            print(f"[{name}] 이미 있어요 (다시 받으려면 --force)")
            continue
        plan_fn, install_fn = STEPS[name]
        plan = plan_fn()
        print(f"[{name}] {plan['name']}  {plan.get('version', '')}\n  {plan['url']}")
        if args.check:
            continue
        with tempfile.TemporaryDirectory(prefix="mh-engine-") as tmp:
            install_fn(plan, Path(tmp), engines)
        record[name] = {"file": plan["name"], "url": plan["url"], "version": plan.get("version")}
        record_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{name}] 완료")

    if not args.check:
        print()
        for info in engine_registry.status():
            print(f"  {info['name']:<12} {info['version'] or '없음'}")


if __name__ == "__main__":
    main()
