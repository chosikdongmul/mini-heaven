"""두 파일 비교(파일 비교 도구). 글 파일은 줄 단위, 엑셀은 시트·칸 단위.

- 글: 인코딩이 달라도(CP949와 UTF-8) 내용으로 비교한다. 줄 바꿈 방식(CRLF, LF) 차이는 무시한다.
  바뀐 줄은 줄 안에서 바뀐 글자까지 표시한다. 같은 줄이 길게 이어지면 접는다(앞뒤 3줄만 남김).
- 엑셀: 시트 이름으로 짝을 짓고, 행을 맞춰 본 뒤(중간에 행을 넣거나 빼도 아래가 전부 '바뀜'이 되지 않게) 칸을 비교한다.
  계산식이 아니라 보이는 값(마지막으로 저장된 계산 결과)으로 비교한다.
  화면에 두 시트를 나란히 보여 주도록, 시트마다 짝지은 행 목록(grid)도 만든다: 같음·바뀜(바뀐 칸 번호)·추가·삭제.
  시트가 아주 크면 같은 행은 바뀐 곳 앞뒤만 남기고 접는다.
"""

from __future__ import annotations

import datetime as dt
import re
from difflib import SequenceMatcher
from pathlib import Path

from . import textenc
from .jobs import ToolError

EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}
MAX_LINES = 200_000
MAX_ROWS = 100_000
CONTEXT = 3
MAX_SHOWN = 3000  # 화면·보고서에 보일 변경 수(개수는 전부 센다)


def kind(path: Path) -> str:
    return "excel" if path.suffix.lower() in EXCEL_EXT else "text"


# ---------- 글 ----------

def _segments(a: str, b: str) -> tuple[list, list]:
    """줄 안에서 바뀐 부분: [[글자, 바뀜?], ...]. 거의 다 바뀌었으면 줄 전체를 바뀜으로."""
    sm = SequenceMatcher(None, a, b, autojunk=False)
    if sm.ratio() < 0.3:
        return [[a, True]], [[b, True]]
    sa, sb = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if a[i1:i2]:
            sa.append([a[i1:i2], op != "equal"])
        if b[j1:j2]:
            sb.append([b[j1:j2], op != "equal"])
    return sa, sb


def read_lines(path: Path) -> list[str]:
    try:
        text = textenc.read(path.read_bytes()).text
    except textenc.UnknownEncoding as exc:
        raise ToolError("unknown_encoding", str(exc), name=path.name) from exc
    if "\x00" in text[:8192]:
        raise ToolError("not_text", "", name=path.name)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if len(lines) > MAX_LINES:
        raise ToolError("diff_too_big", "", name=path.name)
    return lines


def text_diff(a_lines: list[str], b_lines: list[str], ignore_space: bool = False) -> dict:
    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip() if ignore_space else s

    sm = SequenceMatcher(None, [norm(x) for x in a_lines], [norm(x) for x in b_lines], autojunk=len(a_lines) > 20_000)
    rows: list[dict] = []
    stats = {"added": 0, "removed": 0, "changed": 0}
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                rows.append({"t": "same", "a": i1 + k + 1, "b": j1 + k + 1, "text": b_lines[j1 + k]})
            continue
        pairs = min(i2 - i1, j2 - j1) if op == "replace" else 0
        for k in range(pairs):
            sa, sb = _segments(a_lines[i1 + k], b_lines[j1 + k])
            rows.append({"t": "change", "a": i1 + k + 1, "b": j1 + k + 1, "sa": sa, "sb": sb})
            stats["changed"] += 1
        for k in range(i1 + pairs, i2):
            rows.append({"t": "del", "a": k + 1, "text": a_lines[k]})
            stats["removed"] += 1
        for k in range(j1 + pairs, j2):
            rows.append({"t": "add", "b": k + 1, "text": b_lines[k]})
            stats["added"] += 1
    return {"kind": "text", "rows": _fold(rows), "stats": stats, "same": not any(stats.values()),
            "lines": [len(a_lines), len(b_lines)]}


def _fold(rows: list[dict]) -> list[dict]:
    """바뀐 곳 앞뒤 CONTEXT줄만 남기고 같은 줄은 접는다. 보일 변경이 너무 많으면 뒤를 자른다."""
    keep = [False] * len(rows)
    for i, r in enumerate(rows):
        if r["t"] != "same":
            for j in range(max(0, i - CONTEXT), min(len(rows), i + CONTEXT + 1)):
                keep[j] = True
    out: list[dict] = []
    hidden = shown = 0
    for i, r in enumerate(rows):
        if not keep[i]:
            hidden += 1
            continue
        if hidden:
            out.append({"t": "skip", "count": hidden})
            hidden = 0
        if r["t"] != "same":
            shown += 1
            if shown > MAX_SHOWN:
                out.append({"t": "more"})
                return out
        out.append(r)
    if hidden and out:
        out.append({"t": "skip", "count": hidden})
    return out


# ---------- 엑셀 ----------

def _show(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if v.time() == dt.time() else v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    return str(v)


def _trim(rows: list[list[str]]) -> list[list[str]]:
    """끝의 빈 행·빈 칸은 비교에서 뺀다(서식만 남은 칸 때문에 '바뀜'이 되지 않게)."""
    out = []
    for r in rows:
        r = list(r)
        while r and r[-1] == "":
            r.pop()
        out.append(r)
    while out and not out[-1]:
        out.pop()
    return out


def _is_ole(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(8) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _read_xls(path: Path) -> dict[str, list[list[str]]]:
    import xlrd

    book = xlrd.open_workbook(str(path))
    sheets = {}
    for sh in book.sheets():
        rows = []
        for r in range(min(sh.nrows, MAX_ROWS + 1)):
            row = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    row.append(_show(xlrd.xldate_as_datetime(cell.value, book.datemode)))
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    row.append(_show(bool(cell.value)))
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    row.append("")
                else:
                    row.append(_show(cell.value))
            rows.append(row)
        sheets[sh.name] = _trim(rows)
    return sheets


def _xlsx_rows(path: Path, data_only: bool) -> dict[str, list[list]]:
    import openpyxl

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=data_only)
    try:
        sheets = {}
        for ws in wb.worksheets:
            rows = []
            for n, row in enumerate(ws.iter_rows(values_only=True)):
                if n > MAX_ROWS:
                    break
                rows.append(list(row))
            sheets[ws.title] = rows
        return sheets
    finally:
        wb.close()


def _read_xlsx(path: Path) -> dict[str, list[list[str]]]:
    """보이는 값(저장된 계산 결과)으로 읽는다. 엑셀이 아닌 프로그램이 만들어 계산 결과가 없는 칸은 계산식을 보여 준다."""
    values = _xlsx_rows(path, data_only=True)
    formulas = None
    out = {}
    for name, rows in values.items():
        shown = []
        for r, row in enumerate(rows):
            cells = []
            for c, v in enumerate(row):
                if v is None:
                    if formulas is None:
                        formulas = _xlsx_rows(path, data_only=False)
                    f_rows = formulas.get(name, [])
                    f = f_rows[r][c] if r < len(f_rows) and c < len(f_rows[r]) else None
                    if isinstance(f, str) and f.startswith("="):
                        v = f
                cells.append(_show(v))
            shown.append(cells)
        out[name] = _trim(shown)
    return out


def read_sheets(path: Path) -> dict[str, list[list[str]]]:
    is_xls = path.suffix.lower() == ".xls"
    if not is_xls and _is_ole(path):
        # 암호 걸린 .xlsx 는 OLE 상자에 싸여 있다
        raise ToolError("encrypted", "", name=path.name)
    try:
        return _read_xls(path) if is_xls else _read_xlsx(path)
    except ToolError:
        raise
    except Exception as exc:  # 깨진 파일, 암호 걸린 .xls 등
        text = str(exc).lower()
        code = "encrypted" if ("encrypt" in text or "password" in text) else "excel_unreadable"
        raise ToolError(code, str(exc)[:300], name=path.name) from exc


def _addr(row: int, col: int) -> str:
    from openpyxl.utils import get_column_letter

    return f"{get_column_letter(col)}{row}"


ROW_SIMILAR = 0.5  # 칸이 이만큼 같아야 '같은 행이 고쳐진 것'으로 본다
TEXT_SIMILAR = 0.7  # 칸이 같지 않아도 글자가 이만큼 비슷하면 같은 행으로 본다(예: '1월 기준' → '2월 기준')
ALIGN_LIMIT = 400  # 이보다 큰 덩어리는 순서대로 짝짓는다(계산이 너무 오래 걸리지 않게)
FUZZY_LIMIT = 2500  # 글자 비교까지 하는 덩어리 크기(행 수 × 행 수)
GRID_CELLS = 200_000  # 화면에 보낼 칸 수. 넘으면 같은 행을 접는다
GRID_COLS = 150  # 화면에 보일 열 수


def _similar(ra: list[str], rb: list[str], fuzzy: bool = False) -> float:
    n = max(len(ra), len(rb))
    if n == 0:
        return 1.0
    pairs = [(ra[c] if c < len(ra) else "", rb[c] if c < len(rb) else "") for c in range(n)]
    score = sum(1 for va, vb in pairs if va == vb) / n
    if score >= ROW_SIMILAR or not fuzzy:
        return score
    filled = [(va, vb) for va, vb in pairs if va or vb]
    text = sum(SequenceMatcher(None, va, vb, autojunk=False).ratio() for va, vb in filled) / len(filled)
    return text if text >= TEXT_SIMILAR else score


def _align(a: list[list[str]], b: list[list[str]]) -> list[tuple[int | None, int | None]]:
    """바뀐 덩어리 안에서 행 짝짓기: 순서를 지키며 비슷한 행끼리(칸의 절반 이상 같음) 짝을 짓는다.
    짝이 없는 행은 추가·삭제. 예: 중간에 한 명이 들어오고 한 명이 빠져도 나머지는 제 짝을 찾는다."""
    n, m = len(a), len(b)
    if n > ALIGN_LIMIT or m > ALIGN_LIMIT:
        k = min(n, m)
        return [(i, i) for i in range(k)] + [(i, None) for i in range(k, n)] + [(None, j) for j in range(k, m)]
    fuzzy = n * m <= FUZZY_LIMIT
    sim = [[_similar(a[i], b[j], fuzzy) for j in range(m)] for i in range(n)]
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best = max(score[i + 1][j], score[i][j + 1])
            if sim[i][j] >= ROW_SIMILAR:
                best = max(best, score[i + 1][j + 1] + sim[i][j])
            score[i][j] = best
    out: list[tuple[int | None, int | None]] = []
    i = j = 0
    while i < n and j < m:
        if sim[i][j] >= ROW_SIMILAR and score[i][j] == score[i + 1][j + 1] + sim[i][j]:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif score[i + 1][j] >= score[i][j + 1]:
            out.append((i, None))
            i += 1
        else:
            out.append((None, j))
            j += 1
    out += [(k, None) for k in range(i, n)] + [(None, k) for k in range(j, m)]
    return out


def _pairs(a: list[list[str]], b: list[list[str]]) -> list[tuple[int | None, int | None]]:
    """두 시트의 행을 위에서부터 짝지은 목록(행 번호는 0부터). 한쪽만 있는 행은 다른 쪽이 None."""
    out: list[tuple[int | None, int | None]] = []
    sm = SequenceMatcher(None, [tuple(r) for r in a], [tuple(r) for r in b], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            out += [(i1 + k, j1 + k) for k in range(i2 - i1)]
            continue
        for ia, jb in _align(a[i1:i2], b[j1:j2]):
            out.append((None if ia is None else i1 + ia, None if jb is None else j1 + jb))
    return out


def _cell(row: list[str], c: int) -> str:
    return row[c] if c < len(row) else ""


def _sheet_diff(a: list[list[str]], b: list[list[str]]) -> tuple[list[dict], list[dict]]:
    """바뀐 곳 목록(결과 파일용)과 나란히 볼 행 목록(화면용)."""
    changes: list[dict] = []
    grid: list[dict] = []
    for ia, jb in _pairs(a, b):
        if ia is not None and jb is not None:
            ra, rb = a[ia], b[jb]
            cols = [c for c in range(max(len(ra), len(rb))) if _cell(ra, c) != _cell(rb, c)]
            if not cols:
                grid.append({"t": "same", "a": ia + 1, "b": jb + 1, "c": rb})
                continue
            for c in cols:
                moved = _addr(ia + 1, c + 1) if ia != jb else None
                changes.append({"t": "cell", "at": _addr(jb + 1, c + 1), "was": moved, "a": _cell(ra, c), "b": _cell(rb, c)})
            grid.append({"t": "change", "a": ia + 1, "b": jb + 1, "ca": ra, "cb": rb, "d": cols})
        elif ia is not None:
            changes.append({"t": "row_removed", "at": str(ia + 1), "a": " | ".join(x for x in a[ia] if x)})
            grid.append({"t": "del", "a": ia + 1, "ca": a[ia]})
        else:
            changes.append({"t": "row_added", "at": str(jb + 1), "b": " | ".join(x for x in b[jb] if x)})
            grid.append({"t": "add", "b": jb + 1, "cb": b[jb]})
    return changes, grid


def _view(grid: list[dict]) -> dict:
    """화면에 보낼 행 목록: 열이 너무 많으면 자르고, 칸이 너무 많으면 같은 행을 접는다."""
    width = max((len(r.get(k, ())) for r in grid for k in ("c", "ca", "cb")), default=0)
    cols = min(width, GRID_COLS)
    if width > GRID_COLS:
        for r in grid:
            for k in ("c", "ca", "cb"):
                if k in r:
                    r[k] = r[k][:GRID_COLS]
            if "d" in r:
                r["d"] = [c for c in r["d"] if c < GRID_COLS]
    folded = len(grid) * max(cols, 1) > GRID_CELLS
    return {"cols": cols, "cols_cut": width > GRID_COLS, "folded": folded, "grid": _fold(grid) if folded else grid}


def excel_diff(a_path: Path, b_path: Path) -> dict:
    a, b = read_sheets(a_path), read_sheets(b_path)
    sheets = []
    total = 0
    for name in list(a) + [n for n in b if n not in a]:
        if name not in b or name not in a:
            removed = name not in b
            rows = a[name] if removed else b[name]
            grid = [{"t": "del", "a": i + 1, "ca": r} if removed else {"t": "add", "b": i + 1, "cb": r} for i, r in enumerate(rows)]
            sheets.append({"name": name, "status": "removed" if removed else "added", "changes": [], "more": 0, "count": 1,
                           **_view(grid)})
            total += 1
            continue
        changes, grid = _sheet_diff(a[name], b[name])
        total += len(changes)
        sheets.append({"name": name, "status": "changed" if changes else "same",
                       "changes": changes[:MAX_SHOWN], "more": max(0, len(changes) - MAX_SHOWN),
                       "count": len(changes), **_view(grid)})
    return {"kind": "excel", "sheets": sheets, "same": total == 0, "total": total}


def compare(a_path: Path, b_path: Path, ignore_space: bool = False) -> dict:
    if kind(a_path) != kind(b_path):
        raise ToolError("diff_mixed", "", a=a_path.name, b=b_path.name)
    if kind(a_path) == "excel":
        return excel_diff(a_path, b_path)
    return text_diff(read_lines(a_path), read_lines(b_path), ignore_space)
