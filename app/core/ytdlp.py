"""yt-dlp 도우미: 공통 인자, 링크 정보 읽기, 형식 고르기, 진행률 읽기, 오류 분류."""

from __future__ import annotations

import json
import re
from typing import Any

from . import engines

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)

# 받은 줄에서 진행률을 읽기 위한 표시
PROGRESS_TEMPLATE = (
    "download:MHPROG|%(progress.downloaded_bytes)s|%(progress.total_bytes)s"
    "|%(progress.total_bytes_estimate)s|%(info.playlist_index)s|%(info.n_entries)s"
)


def base_args() -> list[str]:
    """사용자 PC의 yt-dlp 설정 파일은 무시하고, 앱에 든 FFmpeg·Deno를 쓰게 한다."""
    args = ["--ignore-config", "--no-color", "--encoding", "utf-8"]
    ffmpeg = engines.find("ffmpeg")
    if ffmpeg:
        args += ["--ffmpeg-location", str(ffmpeg.parent)]
    deno = engines.find("deno")
    if deno:
        # 유튜브 서명 풀기에 필요한 JS 실행기
        args += ["--no-js-runtimes", "--js-runtimes", f"deno:{deno}"]
    return args


def first_url(text: str | None) -> str | None:
    if not text or len(text) > 4000:
        return None
    m = URL_RE.search(text)
    return m.group(0).rstrip(".,)") if m else None


# ---------- 오류 ----------

# (찾을 글자, 오류 코드, 엔진 업데이트로 고쳐질 수 있는지)
_ERRORS = [
    (r"Unsupported URL|is not a valid URL|No video formats found", "dl_unsupported", False),
    (r"confirm your age|age-restricted|inappropriate for some users", "dl_age", False),
    (r"members-only|Join this channel|channel's members", "dl_members", False),
    (r"Private video|Video unavailable|This video is unavailable|has been removed|does not exist|HTTP Error 404", "dl_unavailable", False),
    (r"not a bot|Sign in to confirm", "dl_blocked", True),
    (r"getaddrinfo|Unable to download webpage|timed out|Connection (?:reset|refused|aborted)|No connection|Network is unreachable", "dl_network", False),
]


def classify(text: str) -> tuple[str, bool]:
    for pattern, code, updatable in _ERRORS:
        if re.search(pattern, text, re.I):
            return code, updatable
    # 403, 형식 없음, 서명 오류 등 대부분은 유튜브가 바뀐 탓이라 엔진 업데이트로 고쳐진다
    return "dl_failed", True


def error_lines(lines: list[str]) -> str:
    picked = [l for l in lines if l.startswith(("ERROR", "WARNING")) and "MHPROG" not in l]
    return "\n".join(picked[-8:]) or "\n".join(lines[-8:])


# ---------- 정보 ----------

def info(url: str) -> dict[str, Any]:
    """제목·썸네일·길이·화질 목록. 재생목록이면 개수와 앞부분 제목."""
    out = engines.capture("yt-dlp", [*base_args(), "-J", "--flat-playlist", "--no-warnings", url], timeout=90)
    text = (out.stdout or b"").decode("utf-8", "replace")
    if out.returncode != 0 or not text.strip():
        err = (out.stderr or b"").decode("utf-8", "replace")
        code, updatable = classify(err)
        return {"error": code, "update_retry": updatable, "detail": err.strip()[-600:]}
    data = json.loads(text)
    if data.get("_type") == "playlist":
        entries = [e for e in data.get("entries") or [] if e]
        return {
            "kind": "playlist",
            "title": data.get("title") or "",
            "channel": data.get("channel") or data.get("uploader") or "",
            "count": data.get("playlist_count") or len(entries),
            "entries": [{"title": e.get("title") or "", "duration": e.get("duration")} for e in entries[:5]],
            "thumbnail": _thumb(data) or (_thumb(entries[0]) if entries else None),
            "duration": sum(e.get("duration") or 0 for e in entries) or None,
            "heights": [],
        }
    heights = sorted(
        {f["height"] for f in data.get("formats") or [] if f.get("height") and f.get("vcodec") not in (None, "none")},
        reverse=True,
    )
    return {
        "kind": "video",
        "title": data.get("title") or "",
        "channel": data.get("channel") or data.get("uploader") or "",
        "duration": data.get("duration"),
        "thumbnail": _thumb(data),
        "heights": heights,
        "in_playlist": bool(re.search(r"[?&]list=", url)),
        # 실시간 방송(지금부터 녹화) / 아직 시작 안 한 방송
        "live": bool(data.get("is_live")) or data.get("live_status") == "is_live",
        "upcoming": data.get("live_status") == "is_upcoming",
    }


def _thumb(data: dict) -> str | None:
    if data.get("thumbnail"):
        return data["thumbnail"]
    thumbs = [t for t in data.get("thumbnails") or [] if t.get("url")]
    return thumbs[-1]["url"] if thumbs else None


# ---------- 형식 ----------

AUDIO_FORMATS = ("mp3", "m4a")


def format_args(options: dict[str, Any]) -> list[str]:
    kind = options.get("format", "mp4")
    if kind in AUDIO_FORMATS:
        kbps = options.get("audio_quality", "192")
        sel = "ba[ext=m4a]/ba/b" if kind == "m4a" else "ba/b"
        return ["-f", sel, "-x", "--audio-format", kind, "--audio-quality", f"{kbps}K"]
    quality = options.get("quality", "best")
    res = "res" if quality == "best" else f"res:{quality}"
    # 같은 화질이면 어디서나 재생되는 H.264 > VP9 순(AV1은 뒤로), 소리는 AAC
    return ["-f", "bv*+ba/b", "-S", f"{res},vcodec:h264,acodec:m4a", "--merge-output-format", "mp4"]


def live_format_args(options: dict[str, Any]) -> list[str]:
    """실시간 방송: 화면·소리를 따로 받아 합친다(유튜브 라이브는 따로 옴). 소리만이면 소리 흐름만."""
    if options.get("format", "mp4") in AUDIO_FORMATS:
        return ["-f", "ba/b"]
    quality = options.get("quality", "best")
    cap = "" if quality == "best" else f"[height<={quality}]"
    return ["-f", f"bv*{cap}+ba/b{cap}/b"]


def live_args(url: str, options: dict[str, Any], outdir: str) -> list[str]:
    """지금부터 녹화: 받는 동안 파일은 MPEG-TS(.part)로 쌓이므로 중간에 끊어도 받은 데까지 쓸 수 있다."""
    return [*base_args(), "--newline", "--no-mtime", "-P", outdir, "-o", "%(title).120B.%(ext)s", "--no-playlist",
            "--hls-use-mpegts", *live_format_args(options), "--", url]


def download_args(url: str, options: dict[str, Any], outdir: str, extra: list[str] | None = None) -> list[str]:
    playlist = bool(options.get("playlist"))
    # 재생목록도 폴더를 만들지 않고 파일로 바로(번호를 앞에 붙여 순서대로)
    template = "%(playlist_index)03d %(title).140B.%(ext)s" if playlist else "%(title).150B.%(ext)s"
    args = [
        *base_args(), "--newline", "--progress-template", PROGRESS_TEMPLATE,
        "--no-mtime", "-P", outdir, "-o", template,
        "--yes-playlist" if playlist else "--no-playlist",
        *format_args(options),
    ]
    if options.get("subtitles"):
        args += ["--write-subs", "--write-auto-subs", "--sub-langs", "ko.*,en.*,-live_chat", "--convert-subs", "srt"]
    if options.get("thumbnail"):
        args += ["--write-thumbnail", "--convert-thumbnails", "jpg"]
    return [*args, *(extra or []), "--", url]


def expected_streams(options: dict[str, Any]) -> int:
    return 1 if options.get("format") in AUDIO_FORMATS else 2


def parse_progress(line: str) -> tuple[float | None, int | None, int | None]:
    """MHPROG 줄 → (이 파일 진행 0~1, 목록 번호, 목록 개수)"""
    if not line.startswith("MHPROG|"):
        return None, None, None
    _, done, total, estimate, index, count = (line.split("|") + [""] * 6)[:6]

    def num(v):
        try:
            return float(v)
        except ValueError:
            return None

    d, t = num(done), num(total) or num(estimate)
    frac = min(1.0, d / t) if d is not None and t else None
    idx, n = num(index), num(count)
    return frac, int(idx) if idx else None, int(n) if n else None
