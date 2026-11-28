"""형식 변환: 그대로 옮겨 담을 수 있으면 복사(빠르고 화질 그대로), 아니면 다시 압축한다."""

from __future__ import annotations

from pathlib import Path

from app.core import media
from app.core.jobs import ToolError


def run(ctx, inputs, options):
    src = Path(inputs[0])
    info = media.probe(src)
    ext = "." + options.get("format", "mp4")
    audio_only = ext in media.AUDIO_EXTS

    if audio_only:
        if not info["has_audio"]:
            raise ToolError("no_audio")
        kbps = int(options.get("quality") or 192) if ext in (".mp3", ".m4a") else None
        same_codec = media.can_copy(ext, "audio", info["acodec"])
        # 같은 코덱이고 원본 음질이 고른 음질보다 높지 않으면 다시 압축하지 않는다(음질이 더 나빠지지 않게)
        copy = same_codec and (kbps is None or (info["audio_bitrate"] or 0) <= kbps * 1000 + 8000)
        codec = ["-c:a", "copy"] if copy else media.audio_encode_args(ext, media.bitrate_for(info, kbps))
        args = ["-i", str(src), "-map", "0:a:0", "-vn", *codec]
    else:
        if not info["has_video"]:
            raise ToolError("need_video")
        args = ["-i", str(src), "-map", "0:v:0"]
        args += ["-c:v", "copy"] if media.can_copy(ext, "video", info["vcodec"]) else media.video_encode_args(ext)
        if info["has_audio"]:
            args += ["-map", "0:a:0"]
            args += ["-c:a", "copy"] if media.can_copy(ext, "audio", info["acodec"]) else media.audio_encode_args(ext, media.bitrate_for(info))
    out = ctx.new_output(src, ext=ext)
    media.run_ffmpeg(ctx, [*args, *media.container_args(ext), str(out)], info["duration"])
