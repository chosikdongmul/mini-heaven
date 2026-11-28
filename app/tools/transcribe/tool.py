"""받아쓰기: 음성 인식 결과를 문단으로 묶어 TXT 또는 Word(DOCX)로."""

from __future__ import annotations

from pathlib import Path

from app.core import speech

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


def run(ctx, inputs, options):
    src = Path(inputs[0])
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
