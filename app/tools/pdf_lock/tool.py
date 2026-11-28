"""PDF 암호 걸기(AES-256) / 풀기(본인 파일)."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.core import pdf
from app.core.jobs import ToolError


def _lock(ctx, src: Path, password: str) -> None:
    if len(password) < 4:
        raise ToolError("short_password")
    with pdf.open_pdf(src) as doc:
        perm = pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ACCESSIBILITY
        doc.save(ctx.new_output(src, ext=".pdf", task="암호"), encryption=pymupdf.PDF_ENCRYPT_AES_256,
                 user_pw=password, owner_pw=password, permissions=perm, garbage=3, deflate=True)


def _unlock(ctx, src: Path, password: str) -> None:
    try:
        doc = pymupdf.open(src)
    except Exception as exc:
        raise ToolError("not_pdf", str(exc), name=src.name) from exc
    with doc:
        if not doc.needs_pass and not doc.is_encrypted:
            raise ToolError("not_locked", "", name=src.name)
        if doc.needs_pass and not doc.authenticate(password):
            raise ToolError("wrong_password", "", name=src.name)
        doc.save(ctx.new_output(src, ext=".pdf", task="암호풀기"), encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=3, deflate=True)


def run(ctx, inputs, options):
    src = Path(inputs[0])
    if options.get("mode", "lock") == "unlock":
        _unlock(ctx, src, options.get("password") or "")
    else:
        _lock(ctx, src, options.get("password") or "")
