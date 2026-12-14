"""6단계 파일 도구: 파일 비교(글·엑셀)."""

from __future__ import annotations

import shutil
from pathlib import Path

import openpyxl
import pytest

from app.api import Api
from app.core import diff

FIXTURES = Path(__file__).parent / "fixtures" / "docs"


@pytest.fixture
def api(tmp_path):
    a = Api()
    a.set_settings({"output_mode": "folder", "output_folder": str(tmp_path / "결과")})
    return a


def run(api, tool, inputs, options=None):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(120)
    return [j for j in api.list_jobs() if j["id"] in {x["id"] for x in jobs}]


def changes(result):
    return [r for r in result["rows"] if r["t"] not in ("same", "skip")]


# ---------- 글 ----------

def test_text_diff_lines_and_inline(tmp_path):
    a = tmp_path / "계약서 초안.txt"
    b = tmp_path / "계약서 수정본 ✍.txt"
    old = [f"{n}조 내용" for n in range(1, 30)]
    new = list(old)
    new[4] = "5조 바뀐 내용"          # 줄 안에서 일부 바뀜
    del new[10]                        # 11조 빠짐
    new.insert(20, "새로 넣은 조항")    # 한 줄 더함
    a.write_bytes("\r\n".join(old).encode("cp949"))   # 인코딩·줄 바꿈이 달라도
    b.write_bytes("\n".join(new).encode("utf-8"))
    r = diff.compare(a, b)
    assert r["stats"] == {"changed": 1, "added": 1, "removed": 1}
    ch = next(x for x in r["rows"] if x["t"] == "change")
    assert ch["a"] == 5 and ch["b"] == 5
    assert ["바뀐 ", True] in ch["sb"] and ["5조 ", False] in ch["sb"]
    assert any(x["t"] == "del" and x["text"] == "11조 내용" for x in r["rows"])
    assert any(x["t"] == "add" and x["text"] == "새로 넣은 조항" for x in r["rows"])
    assert any(x["t"] == "skip" for x in r["rows"])  # 같은 줄은 접힘
    # 바뀐 곳 앞뒤 3줄만 남는다
    assert sum(1 for x in r["rows"] if x["t"] == "same") <= 3 * 2 * 3


def test_text_same_and_ignore_space(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_bytes("가 나\n다\n".encode("utf-8"))
    b.write_bytes("﻿가 나\r\n다\r\n".encode("utf-8"))  # BOM·CRLF만 다름
    assert diff.compare(a, b)["same"]
    b.write_bytes("가   나 \n다\n".encode("utf-8"))
    assert not diff.compare(a, b)["same"]
    assert diff.compare(a, b, ignore_space=True)["same"]


def test_text_report_and_swap(api, tmp_path):
    a, b = tmp_path / "메모 1.txt", tmp_path / "메모 2.txt"
    a.write_text("사과\n배\n<감>\n", encoding="utf-8")
    b.write_text("사과\n배즙\n<감>\n포도\n", encoding="utf-8")
    p = api.diff_preview([str(a), str(b)], {})
    assert p["names"] == ["메모 1.txt", "메모 2.txt"] and p["stats"] == {"changed": 1, "added": 1, "removed": 0}
    swapped = api.diff_preview([str(a), str(b)], {"swap": True})
    assert swapped["names"] == ["메모 2.txt", "메모 1.txt"] and swapped["stats"] == {"changed": 1, "added": 0, "removed": 1}
    [job] = run(api, "file_diff", [a, b])
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert out.name == "메모 1_비교.html"
    html = out.read_text(encoding="utf-8")
    assert "<ins>즙</ins>" in html and "&lt;감&gt;" in html and "포도" in html
    assert job["note"]["code"] == "diff_text_saved"


def test_errors(api, tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("같음", encoding="utf-8")
    shutil.copy(a, b)
    [job] = run(api, "file_diff", [a, b])
    assert job["error"]["code"] == "no_difference"
    [job] = run(api, "file_diff", [a])
    assert job["error"]["code"] == "diff_need_two"
    assert api.diff_preview([str(a), str(FIXTURES / "가계부 11월.xlsx")], {})["error"] == "diff_mixed"
    bad = tmp_path / "깨진.xlsx"
    bad.write_bytes(b"PK\x03\x04 broken")
    assert api.diff_preview([str(bad), str(FIXTURES / "가계부 11월.xlsx")], {})["error"] == "excel_unreadable"


# ---------- 엑셀 ----------

def _book(path: Path, sheets: dict[str, list[list]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


ROWS = [["이름", "부서", "월급"], ["홍길동", "영업", 3_000_000], ["김영희", "개발", 4_200_000], ["이철수", "총무", 2_900_000],
        ["박민수", "개발", 3_800_000]]


def test_excel_cells_rows_and_sheets(tmp_path):
    a = _book(tmp_path / "직원 명부 1월.xlsx", {"직원": ROWS, "메모": [["1월 기준"]]})
    new = [list(r) for r in ROWS]
    new[2][2] = 4_500_000                       # 김영희 월급 바뀜
    new.insert(2, ["최신입", "영업", 2_600_000])  # 중간에 한 명 들어옴(아래 행이 밀림)
    del new[4]                                  # 이철수 퇴사(밀린 뒤 기준 5행)
    b = _book(tmp_path / "직원 명부 2월.xlsx", {"직원": new, "부서": [["영업"], ["개발"]]})
    r = diff.compare(a, b)
    sheets = {s["name"]: s for s in r["sheets"]}
    assert sheets["메모"]["status"] == "removed" and sheets["부서"]["status"] == "added"
    ch = sheets["직원"]["changes"]
    cells = [c for c in ch if c["t"] == "cell"]
    # 행이 밀렸어도 김영희의 월급 한 칸만 바뀜으로 나온다(원래 C3 → 지금 C4)
    assert cells == [{"t": "cell", "at": "C4", "was": "C3", "a": "4200000", "b": "4500000"}]
    assert {"t": "row_added", "at": "3", "b": "최신입 | 영업 | 2600000"} in ch
    assert {"t": "row_removed", "at": "4", "a": "이철수 | 총무 | 2900000"} in ch
    assert r["total"] == 3 + 2  # 칸 1 + 행 2 + 시트 2


def test_excel_side_by_side_grid(tmp_path):
    """화면에 나란히 볼 행 목록: 같은 행끼리 맞추고, 한쪽에만 있는 행은 반대쪽이 빈 줄(add/del), 바뀐 칸 번호까지."""
    a = _book(tmp_path / "1월.xlsx", {"직원": ROWS, "메모": [["1월 기준"]], "옛 시트": [["지움"]]})
    new = [list(r) for r in ROWS]
    new[2][2] = 4_500_000
    new.insert(2, ["최신입", "영업", 2_600_000])
    del new[4]
    b = _book(tmp_path / "2월.xlsx", {"직원": new, "메모": [["2월 기준"]], "부서": [["영업"], ["개발"]]})
    sheets = {s["name"]: s for s in diff.compare(a, b)["sheets"]}
    staff = sheets["직원"]
    assert staff["cols"] == 3 and not staff["folded"] and not staff["cols_cut"]
    assert [(r["t"], r.get("a"), r.get("b")) for r in staff["grid"]] == [
        ("same", 1, 1), ("same", 2, 2),
        ("add", None, 3),        # 왼쪽(원래)에는 빈 줄
        ("change", 3, 4),        # 행이 밀렸어도 김영희끼리 짝
        ("del", 4, None),        # 오른쪽(바뀐 것)에는 빈 줄
        ("same", 5, 5),
    ]
    change = staff["grid"][3]
    assert change["d"] == [2] and change["ca"][2] == "4200000" and change["cb"][2] == "4500000"
    assert staff["grid"][0]["c"] == ["이름", "부서", "월급"]
    # 칸 하나짜리 행에서 글자만 조금 바뀌면 '행 삭제 + 행 추가'가 아니라 '바뀐 칸'
    assert sheets["메모"]["count"] == 1
    assert sheets["메모"]["grid"] == [{"t": "change", "a": 1, "b": 1, "ca": ["1월 기준"], "cb": ["2월 기준"], "d": [0]}]
    assert sheets["메모"]["changes"] == [{"t": "cell", "at": "A1", "was": None, "a": "1월 기준", "b": "2월 기준"}]
    # 새로 생긴 시트·없어진 시트는 한쪽에만 행이 있다
    assert [r["t"] for r in sheets["부서"]["grid"]] == ["add", "add"] and sheets["부서"]["count"] == 1
    assert sheets["옛 시트"]["grid"] == [{"t": "del", "a": 1, "ca": ["지움"]}]


def test_excel_whole_row_swap_stays_add_and_remove(tmp_path):
    """전혀 다른 사람으로 바뀐 행은 억지로 짝짓지 않는다(없어진 행 + 새로 생긴 행)."""
    a = _book(tmp_path / "가.xlsx", {"표": ROWS})
    new = [list(r) for r in ROWS]
    new[3] = ["최신입", "영업", 2_600_000]
    b = _book(tmp_path / "나.xlsx", {"표": new})
    [sheet] = diff.compare(a, b)["sheets"]
    assert [r["t"] for r in sheet["grid"]] == ["same", "same", "same", "del", "add", "same"]


def test_excel_big_sheet_folds_same_rows(tmp_path, monkeypatch):
    """칸이 아주 많으면 같은 행은 바뀐 곳 앞뒤만 남기고 접는다. 열이 너무 많으면 앞쪽만."""
    rows = [[f"이름{i}", i] for i in range(1, 201)]
    new = [list(r) for r in rows]
    new[99][1] = -1
    a = _book(tmp_path / "가.xlsx", {"표": rows})
    b = _book(tmp_path / "나.xlsx", {"표": new})
    monkeypatch.setattr(diff, "GRID_CELLS", 100)
    monkeypatch.setattr(diff, "GRID_COLS", 1)
    [sheet] = diff.compare(a, b)["sheets"]
    assert sheet["folded"] and sheet["cols_cut"] and sheet["cols"] == 1
    grid = sheet["grid"]
    assert [r["t"] for r in grid] == ["skip"] + ["same"] * 3 + ["change"] + ["same"] * 3 + ["skip"]
    assert grid[0]["count"] == 96 and grid[-1]["count"] == 97
    assert grid[4]["ca"] == ["이름100"] and grid[4]["d"] == []  # 바뀐 B열은 화면에서 잘렸지만 개수는 센다
    assert sheet["count"] == 1


def test_excel_report_file(api, tmp_path):
    a = _book(tmp_path / "가.xlsx", {"표": ROWS})
    new = [list(r) for r in ROWS]
    new[1][1] = "마케팅"
    b = _book(tmp_path / "나.xlsx", {"표": new})
    [job] = run(api, "file_diff", [a, b])
    assert job["state"] == "done", job["error"]
    out = Path(job["outputs"][0])
    assert out.name == "가_비교.xlsx"
    ws = openpyxl.load_workbook(out).active
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    assert rows[2] == ["표", "B2", "값 바뀜", "영업", "마케팅"]
    assert job["note"] == {"code": "diff_excel_saved", "params": {"count": 1}}


def test_excel_old_format_and_formula_without_value():
    """옛 형식(.xls)도 읽는다. 엑셀이 아닌 프로그램이 만든 계산식(결과값 없음)은 계산식으로 보여 준다."""
    xlsx = diff.read_sheets(FIXTURES / "가계부 11월.xlsx")
    xls = diff.read_sheets(FIXTURES / "가계부 11월 (옛 형식).xls")
    assert xlsx["11월"][:4] == xls["11월"][:4]
    assert xlsx["11월"][4] == ["", "합계", "=SUM(C2:C4)"] and xls["11월"][4] == ["", "합계", "105000"]


def test_excel_encrypted(tmp_path):
    """암호 걸린 엑셀은 이유를 알려 준다."""
    from msoffcrypto.format.ooxml import OOXMLFile

    plain = _book(tmp_path / "plain.xlsx", {"표": ROWS})
    locked = tmp_path / "암호 걸린 명부.xlsx"
    with open(plain, "rb") as f, open(locked, "wb") as out:
        OOXMLFile(f).encrypt("1234", out)
    with pytest.raises(Exception) as e:
        diff.read_sheets(locked)
    assert e.value.code == "encrypted"
