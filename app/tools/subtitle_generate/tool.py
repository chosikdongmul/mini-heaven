"""자막 자동 생성: 음성 인식 결과를 SRT로. 결과 화면에서 문장·시간을 고쳐 다시 저장할 수 있다."""

from __future__ import annotations

from pathlib import Path

from app.core import speech


def needed_engines(options) -> list[str]:
    return ["model_whisper", "model_diarize"] if options.get("speakers", "off") != "off" else ["model_whisper"]


def run(ctx, inputs, options):
    src = Path(inputs[0])
    cues, _ = speech.transcribe(ctx, src, options.get("language", "ko"), options.get("accuracy") == "accurate",
                                options.get("speakers", "off"))
    for c in cues:  # 자막 줄 앞에 '사람1: '
        if c.speaker is not None:
            c.text = f"{speech.speaker_label(c.speaker)}: {c.text}"
    ctx.new_output(src, ext=".srt").write_text(speech.to_srt(cues), encoding="utf-8-sig")
