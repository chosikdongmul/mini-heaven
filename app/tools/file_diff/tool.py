"""파일 비교: 화면에서는 preview()로 바로 보여 주고, 실행하면 비교 결과를 파일로 남긴다(원래 파일 옆).

- 글 파일: 나란히 보는 HTML(브라우저로 열림)
- 엑셀: '바뀐 곳' 목록 엑셀(시트, 위치, 원래 값, 바뀐 값). 원본 엑셀을 고쳐 쓰지 않는다(차트·그림이 빠질 수 있어서).
"""

from __future__ import annotations

import html
from pathlib import Path

from app.core import diff
from app.core.jobs import ToolError


def _pair(inputs: list[str], options: dict) -> tuple[Path, Path]:
    if len(inputs) != 2:
        raise ToolError("diff_need_two", "", count=len(inputs))
    a, b = Path(inputs[0]), Path(inputs[1])
    return (b, a) if options.get("swap") else (a, b)


def preview(inputs: list[str], options: dict) -> dict:
    a, b = _pair(inputs, options)
    result = diff.compare(a, b, bool(options.get("ignore_space")))
    result["names"] = [a.name, b.name]
    return result


def run(ctx, inputs, options):
    a, b = _pair(inputs, options)
    ctx.progress(0.1)
    result = diff.compare(a, b, bool(options.get("ignore_space")))
    if result["same"]:
        raise ToolError("no_difference", "", a=a.name, b=b.name)
    ctx.check_cancel()
    ctx.progress(0.7)
    if result["kind"] == "text":
        ctx.new_output(a, ext="html").write_text(_html(result, a.name, b.name), encoding="utf-8")
        s = result["stats"]
        ctx.note("diff_text_saved", changed=s["changed"], added=s["added"], removed=s["removed"])
    else:
        _xlsx(result, a.name, b.name, ctx.new_output(a, ext="xlsx"))
        ctx.note("diff_excel_saved", count=result["total"])


# ---------- 보고서 ----------

_CSS = """
body { font-family: 'Malgun Gothic', sans-serif; margin: 24px; color: #1f2430; }
h1 { font-size: 20px; margin: 0 0 6px; }
p.sum { color: #555; margin: 0 0 16px; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; font-family: Consolas, 'Malgun Gothic', monospace; font-size: 13px; }
th { background: #f1f3f6; text-align: left; padding: 6px 8px; border: 1px solid #d9dde3; }
td { padding: 2px 8px; border-left: 1px solid #e5e8ec; border-right: 1px solid #e5e8ec; white-space: pre-wrap; word-break: break-all; vertical-align: top; }
td.no { width: 52px; color: #8a919c; text-align: right; }
tr.del td.a, tr.change td.a { background: #ffecec; }
tr.add td.b, tr.change td.b { background: #e6f6ea; }
del { background: #ffc4c4; text-decoration: none; }
ins { background: #a9e7b8; text-decoration: none; }
tr.skip td { background: #f7f8fa; color: #8a919c; text-align: center; font-family: 'Malgun Gothic', sans-serif; }
"""


def _seg(parts: list, tag: str) -> str:
    return "".join(f"<{tag}>{html.escape(t)}</{tag}>" if changed else html.escape(t) for t, changed in parts)


def _html(result: dict, a: str, b: str) -> str:
    s = result["stats"]
    rows = []
    for r in result["rows"]:
        t = r["t"]
        if t == "skip":
            rows.append(f'<tr class="skip"><td colspan="4">같은 줄 {r["count"]:,}개</td></tr>')
        elif t == "more":
            rows.append('<tr class="skip"><td colspan="4">바뀐 곳이 너무 많아 여기까지만 보여요</td></tr>')
        elif t == "same":
            text = html.escape(r["text"])
            rows.append(f'<tr><td class="no">{r["a"]}</td><td class="a">{text}</td><td class="no">{r["b"]}</td><td class="b">{text}</td></tr>')
        elif t == "change":
            rows.append(f'<tr class="change"><td class="no">{r["a"]}</td><td class="a">{_seg(r["sa"], "del")}</td>'
                        f'<td class="no">{r["b"]}</td><td class="b">{_seg(r["sb"], "ins")}</td></tr>')
        elif t == "del":
            rows.append(f'<tr class="del"><td class="no">{r["a"]}</td><td class="a">{html.escape(r["text"])}</td><td class="no"></td><td class="b"></td></tr>')
        elif t == "add":
            rows.append(f'<tr class="add"><td class="no"></td><td class="a"></td><td class="no">{r["b"]}</td><td class="b">{html.escape(r["text"])}</td></tr>')
    return (
        f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>파일 비교: {html.escape(a)} ↔ {html.escape(b)}</title>'
        f"<style>{_CSS}</style></head><body>"
        f"<h1>{html.escape(a)} ↔ {html.escape(b)}</h1>"
        f'<p class="sum">바뀐 줄 {s["changed"]:,}개 · 더한 줄 {s["added"]:,}개 · 뺀 줄 {s["removed"]:,}개</p>'
        f'<table><colgroup><col style="width:52px"><col><col style="width:52px"><col></colgroup>'
        f"<tr><th></th><th>{html.escape(a)} (원래)</th><th></th><th>{html.escape(b)} (바뀐 것)</th></tr>"
        + "".join(rows) + "</table></body></html>"
    )


KIND_LABEL = {"cell": "값 바뀜", "row_added": "행 추가", "row_removed": "행 삭제"}


def _xlsx(result: dict, a: str, b: str, out: Path) -> None:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "바뀐 곳"
    ws.append([f"{a} ↔ {b}", "", "", f"바뀐 곳 {result['total']:,}개"])
    ws.append(["시트", "위치", "종류", f"원래 값 ({a})", f"바뀐 값 ({b})"])
    bold = Font(bold=True)
    for c in ws[1] + ws[2]:
        c.font = bold
    fills = {"cell": "FFF4CC", "row_added": "E6F6EA", "row_removed": "FFECEC"}
    for sheet in result["sheets"]:
        if sheet["status"] in ("added", "removed"):
            ws.append([sheet["name"], "", "시트 추가" if sheet["status"] == "added" else "시트 삭제", "", ""])
            continue
        for ch in sheet["changes"]:
            where = ch["at"] if ch["t"] == "cell" else f"{ch['at']}행"
            if ch.get("was"):
                where += f" (원래 {ch['was']})"
            ws.append([sheet["name"], where, KIND_LABEL[ch["t"]], ch.get("a", ""), ch.get("b", "")])
            fill = PatternFill("solid", fgColor=fills[ch["t"]])
            for c in ws[ws.max_row][2:5]:
                c.fill = fill
        if sheet.get("more"):
            ws.append([sheet["name"], "", f"그 밖에 {sheet['more']:,}곳 더", "", ""])
    for col, width in zip("ABCDE", (16, 18, 12, 40, 40)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=3):
        for c in row[3:5]:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A3"
    wb.save(out)
