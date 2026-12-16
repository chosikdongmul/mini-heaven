"""받아쓰기: 음성 인식 결과를 문단으로 묶어 TXT 또는 Word(DOCX)로."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from app.core import media, micrec, speech
from app.core.jobs import ToolError

PARAGRAPH_GAP = 1.5  # 이만큼(초) 쉬면 새 문단


def needed_engines(options) -> list[str]:
    return ["model_whisper", "model_diarize"] if options.get("speakers", "off") != "off" else ["model_whisper"]


def _paragraphs(cues):
    """쉬는 곳(1.5초)이나 말한 사람이 바뀌는 곳에서 문단을 나눈다."""
    groups, current, last_end = [], [], None
    for c in cues:
        if current and ((last_end is not None and c.start - last_end > PARAGRAPH_GAP) or c.speaker != current[-1].speaker):
            groups.append(current)
            current = []
        current.append(c)
        last_end = c.end
    if current:
        groups.append(current)
    return groups


def _clock(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


def _record(ctx, options) -> Path:
    """마이크로 녹음하고(끝내기를 누를 때까지) M4A로 저장한 파일을 돌려준다. 취소돼도 녹음은 WAV로 남긴다."""
    device = str(options.get("mic") or "")
    if not device:
        raise ToolError("mic_none")
    folder = ctx.output_folder("documents")
    folder.mkdir(parents=True, exist_ok=True)
    stem = "녹음 " + dt.datetime.now().strftime("%Y-%m-%d %H-%M")
    n = 1
    while (folder / f"{stem}.wav").exists() or (folder / f"{stem}.m4a").exists():
        n += 1
        stem = stem.split(" (")[0] + f" ({n})"
    wav = folder / f"{stem}.wav"
    ctx.set_inputs([str(wav)])
    ctx.progress(0.0, "mic_starting")

    def report(state: str, seconds: float, loud: float) -> None:
        ctx.status(0.0, "mic_paused" if state == "paused" else "mic_recording", time=_clock(seconds), level=loud)

    try:
        result = micrec.record(wav, device, report, lambda: ctx.cancelled)
    except micrec.MicError as exc:
        raise ToolError("mic_failed", exc.detail) from None
    ctx.check_cancel()  # 취소: 녹음(WAV)은 지우지 않고 남긴다
    if not result["stopped"]:
        ctx.note("mic_interrupted", time=_clock(result["seconds"]))
    m4a = wav.with_suffix(".m4a")
    try:
        media.run_ffmpeg(ctx, ["-i", str(wav), "-c:a", "aac", "-b:a", "96k", str(m4a)], result["seconds"],
                         span=(0.0, 0.02), message="mic_saving")
    except ToolError:
        m4a.unlink(missing_ok=True)
        m4a = wav  # 못 바꾸면 WAV 그대로 받아쓴다
    else:
        wav.unlink(missing_ok=True)
    ctx.set_inputs([str(m4a)])
    ctx.add_result([str(m4a)])
    return m4a


def run(ctx, inputs, options):
    recording = not inputs and options.get("record")
    if recording:
        micrec.keep_awake(True)  # 녹음하고 받아쓰는 동안 잠자기로 들어가지 않게
    try:
        _transcribe(ctx, _record(ctx, options) if recording else Path(inputs[0]), options)
    finally:
        if recording:
            micrec.keep_awake(False)


def _transcribe(ctx, src: Path, options) -> None:
    cues, _ = speech.transcribe(ctx, src, options.get("language", "ko"), options.get("accuracy") == "accurate",
                                options.get("speakers", "off"))
    stamps = options.get("timestamps", True)

    def head(g) -> str:
        who = speech.speaker_label(g[0].speaker)
        return ((speech.clock(g[0].start) + " ") if stamps else "") + (f"{who}: " if who else "")

    paragraphs = [head(g) + " ".join(c.text for c in g) for g in _paragraphs(cues)]
    if options.get("format") == "docx":
        from docx import Document

        doc = Document()
        doc.add_heading(src.stem, level=1)
        for p in paragraphs:
            doc.add_paragraph(p)
        doc.save(ctx.new_output(src, ext=".docx"))
    else:
        ctx.new_output(src, ext=".txt").write_text("\n\n".join(paragraphs) + "\n", encoding="utf-8-sig")
