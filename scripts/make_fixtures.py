"""tests/fixtures 의 미디어 샘플을 FFmpeg로 만든다(저작권 없는 합성 영상·소리).

    python scripts/make_fixtures.py

결과 파일은 저장소에 함께 커밋한다. 이 스크립트는 다시 만들 때만 쓴다.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core import engines  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "media"

# (파일 이름, ffmpeg 인자)
SAMPLES = [
    # 2초마다 키프레임: 빠른 자르기(무손실)가 어긋나는 것을 확인할 수 있게
    ("가족 여행 🎉.mp4", [
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-g", "60", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-shortest", "-movflags", "+faststart",
    ]),
    ("회의 녹화.mov", [
        "-f", "lavfi", "-i", "testsrc=size=480x270:rate=25:duration=4",
        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=44100:duration=4",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-shortest",
    ]),
    ("소리 없는 영상.mp4", [
        "-f", "lavfi", "-i", "smptebars=size=640x360:rate=30:duration=3",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
    ]),
    # 소리 크기가 오르내리는 노래 대용
    ("노래 샘플.mp3", [
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100:duration=5",
        "-af", "volume='0.3+0.25*sin(2*PI*t/2.5)':eval=frame,aformat=channel_layouts=stereo",
        "-c:a", "libmp3lame", "-b:a", "128k",
    ]),
    # 작게 녹음된 목소리 대용
    ("목소리 녹음.wav", [
        "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=4",
        "-af", "volume=0.05", "-c:a", "pcm_s16le", "-ac", "1",
    ]),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ffmpeg = engines.require("ffmpeg")
    for name, args in SAMPLES:
        target = OUT / name
        subprocess.run([str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y", *args, str(target)], check=True)
        print(f"{name}: {target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
