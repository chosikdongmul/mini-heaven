"""외부 엔진(FFmpeg, yt-dlp …) 찾기와 실행. 도구는 엔진을 반드시 여기를 통해서 부른다."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import paths


@dataclass(frozen=True)
class Engine:
    id: str
    name: str
    exe: str                    # engines/ (또는 vendor/) 아래 상대 경로
    version_args: tuple[str, ...] | None  # None: 실행하지 않고 engines/versions.json 의 기록을 쓴다
    version_pattern: str
    bundled: bool               # True: 설치 파일에 동봉 / False: 처음 쓸 때 받기
    base: str = "engines"       # "vendor": 저장소에 들어 있는 것(vendor/)
    on_path: bool = True        # 개발 PC의 PATH에서도 찾을지
    size_mb: int = 0            # 처음 쓸 때 받는 크기(안내용)


ENGINES: dict[str, Engine] = {
    e.id: e
    for e in (
        Engine("ffmpeg", "FFmpeg", "ffmpeg/bin/ffmpeg.exe", ("-version",), r"ffmpeg version (\S+)", True),
        Engine("ffprobe", "FFprobe", "ffmpeg/bin/ffprobe.exe", ("-version",), r"ffprobe version (\S+)", True),
        Engine("yt-dlp", "yt-dlp", "yt-dlp/yt-dlp.exe", ("--version",), r"(\S+)", True),
        Engine("deno", "Deno", "deno/deno.exe", ("--version",), r"deno (\S+)", True),
        Engine("7zip", "7-Zip", "7zip/7z.exe", (), r"7-Zip (\S+)", True),
        Engine("ghostscript", "Ghostscript", "ghostscript/bin/gswin64c.exe", ("--version",), r"(\S+)", True),
        # 문서 엔진: 처음 쓸 때 받는다(문서 → PDF, 한글 기본 모드)
        Engine("java", "Java (JRE)", "java/bin/java.exe", ("-version",), r'version "([^"]+)"', False, on_path=False, size_mb=46),
        Engine("libreoffice", "LibreOffice", "libreoffice/program/soffice.com", None, "", False, on_path=False, size_mb=360),
        Engine("h2orestart", "H2Orestart", "h2orestart/H2Orestart.oxt", None, "", False, on_path=False, size_mb=1),
        # AI 모델: 처음 쓸 때 받는다(설정의 'AI 모델'에서 지울 수 있음)
        Engine("model_isnet", "배경 지우기 AI 모델", "models/isnet-general-use.onnx", None, "", False, on_path=False, size_mb=171),
        Engine("model_whisper", "음성 인식 AI 모델", "models/whisper-small/model.bin", None, "", False, on_path=False, size_mb=465),
        Engine("model_mdx", "보컬 분리 AI 모델", "models/UVR-MDX-NET-Inst_HQ_3.onnx", None, "", False, on_path=False, size_mb=64),
        Engine("model_rvc", "보이스 모델용 AI 부품", "models/rvc/rmvpe.onnx", None, "", False, on_path=False, size_mb=525),
        Engine("model_supertonic", "자연스러운 한국어 목소리(Supertonic)", "models/supertonic/onnx/vocoder.onnx", None, "", False,
               on_path=False, size_mb=380),
        Engine("model_diarize", "말한 사람 나누기 AI 모델(pyannote·3D-Speaker)", "models/diarize/embedding.onnx", None, "",
               False, on_path=False, size_mb=45),
        Engine("model_spellfix", "맞춤법 교정 AI 모델(neospike-ko-gec)", "models/spellfix/neospike-ko-gec-f16.safetensors", None, "",
               False, on_path=False, size_mb=111),
        # 저장소에 들어 있는 것(scripts/build_hwp2hwpx.py 로 만듦)
        Engine("hwp2hwpx", "hwp2hwpx", "hwp2hwpx/hwp2hwpx-miniheaven.jar", None, "", True, base="vendor", on_path=False),
    )
}

# 콘솔 창이 번쩍이지 않게
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class EngineMissing(Exception):
    def __init__(self, engine_id: str) -> None:
        super().__init__(engine_id)
        self.engine_id = engine_id


class Cancelled(Exception):
    """사용자가 취소했을 때 작업 안에서 올라오는 예외."""


def find(engine_id: str) -> Path | None:
    engine = ENGINES[engine_id]
    base = paths.VENDOR_DIR if engine.base == "vendor" else paths.engines_dir()
    local = base / engine.exe
    if local.is_file():
        return local
    if not engine.on_path:
        return None
    # 개발 PC에 따로 설치된 엔진도 쓸 수 있게 PATH도 본다
    on_path = shutil.which(Path(engine.exe).name)
    return Path(on_path) if on_path else None


def recorded_version(engine_id: str) -> str | None:
    """받을 때 engines/versions.json 에 적어 둔 버전."""
    try:
        record = json.loads((paths.engines_dir() / "versions.json").read_text(encoding="utf-8"))
        return record.get(engine_id, {}).get("version")
    except (OSError, ValueError):
        return None


def record_version(engine_id: str, version: str, **extra) -> None:
    file = paths.engines_dir() / "versions.json"
    try:
        record = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    record[engine_id] = {**record.get(engine_id, {}), "version": version, **extra}
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


def require(engine_id: str) -> Path:
    found = find(engine_id)
    if found is None:
        raise EngineMissing(engine_id)
    return found


_version_cache: dict[tuple[str, str, int, int], str | None] = {}


def version(engine_id: str) -> str | None:
    """엔진 버전. 실행 파일이 바뀌지 않았으면(경로·크기·수정 시각) 다시 실행하지 않는다."""
    engine = ENGINES[engine_id]
    exe = find(engine_id)
    if exe is None:
        return None
    try:
        st = exe.stat()
        key = (engine_id, str(exe), st.st_size, st.st_mtime_ns)
    except OSError:
        return None
    if engine.base == "vendor":
        return "hwplib 1.1.10"
    if engine.version_args is None:
        return recorded_version(engine_id) or "?"
    if key not in _version_cache:
        _version_cache[key] = _read_version(engine, exe)
    return _version_cache[key]


def _read_version(engine: Engine, exe: Path) -> str | None:
    try:
        out = subprocess.run(
            [str(exe), *engine.version_args], capture_output=True, timeout=15,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (out.stdout or b"").decode("utf-8", "replace") + (out.stderr or b"").decode("utf-8", "replace")
    match = re.search(engine.version_pattern, text)
    return match.group(1) if match else "?"


def status() -> list[dict]:
    return [
        {"id": e.id, "name": e.name, "version": version(e.id), "bundled": e.bundled, "size_mb": e.size_mb}
        for e in ENGINES.values()
    ]


def kill_tree(proc: subprocess.Popen) -> None:
    """엔진이 띄운 하위 프로세스(yt-dlp → ffmpeg 등)까지 끝낸다."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=_NO_WINDOW)
    if proc.poll() is None:
        proc.kill()


def capture(engine_id: str, args: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
    """짧게 끝나는 실행(정보 읽기, 미리보기 그림 만들기). 출력은 bytes로 받는다."""
    exe = require(engine_id)
    return subprocess.run(
        [str(exe), *args], capture_output=True, timeout=timeout,
        stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW,
    )


def run(
    engine_id: str,
    args: list[str],
    *,
    cancel: threading.Event,
    on_line: Callable[[str], None] | None = None,
    cwd: str | os.PathLike | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """엔진을 실행하고 출력 한 줄마다 on_line을 부른다. 취소되면 프로세스를 끝내고 Cancelled를 올린다."""
    exe = require(engine_id)
    proc = subprocess.Popen(
        [str(exe), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        cwd=cwd,
        env=env,
        creationflags=_NO_WINDOW,
    )

    def watch() -> None:
        while proc.poll() is None:
            if cancel.wait(0.2):
                kill_tree(proc)
                return

    threading.Thread(target=watch, daemon=True).start()
    assert proc.stdout is not None
    buf = b""
    # FFmpeg 진행률은 \r로 끝나는 줄이 많아서 \r와 \n 모두에서 끊는다
    while chunk := proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096):
        buf += chunk
        *lines, buf = re.split(rb"[\r\n]", buf)
        if on_line:
            for line in lines:
                if line:
                    on_line(line.decode("utf-8", "replace"))
    if buf and on_line:
        on_line(buf.decode("utf-8", "replace"))
    code = proc.wait()
    if cancel.is_set():
        raise Cancelled()
    return code
