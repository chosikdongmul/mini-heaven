"""3단계 문서 도구: tests/fixtures/docs 샘플로 실제 변환한다.

완료 기준
- 샘플 DOCX·XLSX·PPTX·HWP·HWPX·PDF 변환 성공
- 한컴이 있는 PC와 없는 PC에서 한글 변환이 알맞은 모드로 동작하고 화면에 모드를 보여 줌
  (이 PC에는 한컴이 없어서 고품질 모드는 한글 자동화 개체를 흉내 내어 확인)
- 암호 걸린 파일은 이유를 설명하며 실패

LibreOffice가 필요한 시험은 문서 엔진이 없으면 건너뛴다(scripts 또는 앱의 '엔진 받기'로 받음).
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pymupdf
import pytest

from app.api import Api
from app.core import engines, hwp, pdf

FIX = Path(__file__).parent / "fixtures" / "docs"
need_java = pytest.mark.skipif(engines.find("java") is None, reason="Java 없음(문서 엔진 받기)")
need_office = pytest.mark.skipif(
    engines.find("libreoffice") is None or engines.find("h2orestart") is None, reason="LibreOffice·H2Orestart 없음(문서 엔진 받기)"
)


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def docs(workdir):
    for f in FIX.iterdir():
        shutil.copy2(f, workdir / f.name)
    return workdir


def run(api, tool, inputs, options=None, timeout=300):
    api.clear_finished()
    jobs = api.run_tool(tool, [str(p) for p in inputs], options or {})
    assert api._queue.wait_all(timeout)
    ids = {j["id"] for j in jobs}
    return [j for j in api.list_jobs() if j["id"] in ids]


def ok(api, tool, inputs, options=None):
    jobs = run(api, tool, inputs, options)
    for j in jobs:
        assert j["state"] == "done", j["error"]
    return [Path(o) for j in jobs for o in j["outputs"]]


def fail(api, tool, inputs, options=None):
    [job] = run(api, tool, inputs, options)
    assert job["state"] == "failed", job
    return job["error"]


def pdf_text(path: Path) -> str:
    with pymupdf.open(path) as d:
        return "".join(p.get_text() for p in d)


def pdf_pages(path: Path) -> int:
    with pymupdf.open(path) as d:
        return d.page_count


# ---------- PDF 편집 ----------

def test_pdf_merge(api, docs):
    a = docs / "안내문 3쪽.pdf"
    [out] = ok(api, "pdf_edit", [a, a])
    assert out.name == "안내문 3쪽_합치기.pdf" and pdf_pages(out) == 6


def test_pdf_reorder_rotate_delete(api, docs):
    pages = [{"file": 0, "page": 2, "rotate": 90}, {"file": 0, "page": 0, "rotate": 0}]
    [out] = ok(api, "pdf_edit", [docs / "안내문 3쪽.pdf"], {"pages": pages})
    with pymupdf.open(out) as d:
        assert [p.rotation for p in d] == [90, 0]
        assert ["3쪽" in d[0].get_text(), "1쪽" in d[1].get_text()] == [True, True]


def test_pdf_split(api, docs):
    outs = ok(api, "pdf_edit", [docs / "안내문 3쪽.pdf"], {"output": "each"})
    assert [o.name for o in outs] == ["안내문 3쪽_1쪽.pdf", "안내문 3쪽_2쪽.pdf", "안내문 3쪽_3쪽.pdf"]
    outs = ok(api, "pdf_edit", [docs / "안내문 3쪽.pdf"], {"output": "ranges", "ranges": "1-2, 3"})
    assert [pdf_pages(o) for o in outs] == [2, 1]


def test_pdf_encrypted_explains(api, docs):
    err = fail(api, "pdf_edit", [docs / "암호 걸린 안내문.pdf"])
    assert err["code"] == "encrypted" and err["params"]["name"] == "암호 걸린 안내문.pdf"
    assert api.pdf_thumbnails(str(docs / "암호 걸린 안내문.pdf"))["error"] == "encrypted"


def test_pdf_thumbnails(api, docs):
    t = api.pdf_thumbnails(str(docs / "안내문 3쪽.pdf"))
    assert t["count"] == 3 and all(p.startswith("data:image/jpeg") for p in t["pages"])


def test_parse_ranges():
    assert pdf.parse_ranges("1-3, 5", 6) == [[0, 1, 2], [4]]
    assert pdf.parse_ranges("4-", 6) == [[3, 4, 5]]
    assert pdf.parse_ranges("", 2) == [[0, 1]]
    assert pdf.pages_of("3, 1-2, 2", 5) == [2, 0, 1]
    for bad in ("0", "7", "3-1", "a"):
        with pytest.raises(Exception):
            pdf.parse_ranges(bad, 6)


# ---------- PDF → 문서·그림 ----------

def test_pdf_to_docx(api, docs):
    from docx import Document

    [out] = ok(api, "pdf_convert", [docs / "안내문 3쪽.pdf"], {"target": "docx"})
    text = "\n".join(p.text for p in Document(out).paragraphs)
    assert "미니프로그램천국 시험 문서" in text


def test_pdf_to_images_and_text(api, docs):
    outs = ok(api, "pdf_convert", [docs / "안내문 3쪽.pdf"], {"target": "jpg", "pages": "2-3", "dpi": "100"})
    assert [o.name for o in outs] == ["안내문 3쪽_2쪽.jpg", "안내문 3쪽_3쪽.jpg"]
    assert outs[0].read_bytes()[:2] == b"\xff\xd8"
    [png] = ok(api, "pdf_convert", [docs / "안내문 3쪽.pdf"], {"target": "png", "pages": "1"})
    assert png.read_bytes()[:4] == b"\x89PNG"
    [txt] = ok(api, "pdf_convert", [docs / "안내문 3쪽.pdf"], {"target": "txt"})
    assert "셋째 쪽: 끝." in txt.read_text(encoding="utf-8-sig")


def test_pdf_convert_errors(api, docs):
    assert fail(api, "pdf_convert", [docs / "안내문 3쪽.pdf"], {"target": "png", "pages": "9"})["code"] == "bad_range"
    assert fail(api, "pdf_convert", [docs / "암호 걸린 안내문.pdf"], {"target": "docx"})["code"] == "encrypted"


# ---------- 한글: 파일 살펴보기, 모드 ----------

def test_hwp_inspect(docs):
    assert hwp.inspect(docs / "표 예제.hwp") == {"kind": "hwp", "password": False, "distribution": False}
    assert hwp.inspect(docs / "배포용 문서.hwp")["distribution"] is True
    assert hwp.inspect(docs / "암호 걸린 표.hwp")["password"] is True
    assert hwp.inspect(docs / "표 예제.hwpx")["kind"] == "hwpx"
    with pytest.raises(Exception):
        hwp.inspect(docs / "안내문 3쪽.pdf")


def test_hwp_preview_image(docs):
    assert hwp.preview_image(docs / "그림 예제.hwp").startswith("data:image/")
    assert hwp.preview_image(docs / "표 예제.hwpx").startswith("data:image/png")
    assert hwp.preview_image(docs / "표 예제.hwp") is None  # 미리보기를 저장하지 않은 파일


def test_mode_follows_hancom(monkeypatch, api):
    monkeypatch.setattr(hwp, "hancom_available", lambda: False)
    assert api.hwp_mode() == {"mode": "basic"}
    monkeypatch.setattr(hwp, "hancom_available", lambda: True)
    assert api.hwp_mode() == {"mode": "hancom"}
    assert api.missing_engines("hwp_convert", {"target": "pdf"}) == []  # 한컴이 있으면 받을 것 없음


class FakeHwp:
    """한글 자동화 개체 흉내: 열고 저장한 것을 기록하고, 저장 파일을 만든다."""

    calls: list = []

    def __init__(self):
        self.XHwpWindows = self
        self.Visible = True

    def Item(self, n):
        return self

    def RegisterModule(self, *a):
        FakeHwp.calls.append(("RegisterModule",) + a)

    def SetMessageBoxMode(self, mode):
        pass

    def Open(self, path, fmt, arg):
        FakeHwp.calls.append(("Open", Path(path).name))
        return True

    def SaveAs(self, path, fmt, arg):
        FakeHwp.calls.append(("SaveAs", fmt))
        Path(path).write_bytes(b"%PDF-1.7 fake" if fmt == "PDF" else b"fake")
        return True

    def Clear(self, n):
        pass

    def Quit(self):
        FakeHwp.calls.append(("Quit",))


def test_hancom_mode_uses_hangul_program(monkeypatch, api, docs):
    import win32com.client

    monkeypatch.setattr(hwp, "hancom_available", lambda: True)
    monkeypatch.setattr(win32com.client, "DispatchEx", lambda progid: FakeHwp())
    FakeHwp.calls = []
    [out] = ok(api, "hwp_convert", [docs / "표 예제.hwp"], {"target": "docx"})
    assert out.name == "표 예제_변환.docx"
    assert ("Open", "표 예제.hwp") in FakeHwp.calls and ("SaveAs", "OOXML") in FakeHwp.calls and ("Quit",) in FakeHwp.calls
    # 암호 걸린 파일은 한글 프로그램을 띄우기 전에 거른다
    FakeHwp.calls = []
    assert fail(api, "hwp_convert", [docs / "암호 걸린 표.hwp"], {"target": "pdf"})["code"] == "encrypted"
    assert FakeHwp.calls == []


# ---------- 한글: 기본 모드 ----------

@pytest.fixture
def basic(monkeypatch):
    monkeypatch.setattr(hwp, "hancom_available", lambda: False)


@need_java
def test_hwp_to_hwpx_and_text(api, docs, basic):
    [hwpx] = ok(api, "hwp_convert", [docs / "표 예제.hwp"], {"target": "hwpx"})
    assert hwpx.name == "표 예제_변환.hwpx"
    with zipfile.ZipFile(hwpx) as z:
        assert "Contents/section0.xml" in z.namelist()
    assert hwp.inspect(hwpx)["kind"] == "hwpx"
    [txt] = ok(api, "hwp_convert", [docs / "표 예제.hwp"], {"target": "txt"})
    assert "ABC" in txt.read_text(encoding="utf-8-sig")
    [txt2] = ok(api, "hwp_convert", [docs / "보고서 예제.hwpx"], {"target": "txt"})
    assert "수학" in txt2.read_text(encoding="utf-8-sig")


def test_hwp_errors(api, docs, basic):
    assert fail(api, "hwp_convert", [docs / "암호 걸린 표.hwp"], {"target": "hwpx"})["code"] == "encrypted"
    assert fail(api, "hwp_convert", [docs / "표 예제.hwpx"], {"target": "hwpx"})["code"] == "same_format"


@need_office
@pytest.mark.parametrize("name,expect", [("표 예제.hwp", "ABC"), ("표 예제.hwpx", ""), ("배포용 문서.hwp", "")])
def test_hwp_to_pdf_basic(api, docs, basic, name, expect):
    [out] = ok(api, "hwp_convert", [docs / name], {"target": "pdf"})
    assert out.suffix == ".pdf" and pdf_pages(out) >= 1
    assert expect in pdf_text(out)


@need_office
def test_hwp_to_docx_basic(api, docs, basic):
    from docx import Document

    [out] = ok(api, "hwp_convert", [docs / "표 예제.hwp"], {"target": "docx"})
    doc = Document(out)
    assert doc.tables or doc.paragraphs


# ---------- 문서 → PDF ----------

@need_office
@pytest.mark.parametrize("name,expect", [
    ("여행 계획서.docx", "경포대"),
    ("가계부 11월.xlsx", "장보기"),
    ("모임 안내 발표.pptx", "동네 모임"),
    ("보고서 예제.hwpx", "수학"),
])
def test_doc_to_pdf(api, docs, name, expect):
    [out] = ok(api, "doc_to_pdf", [docs / name])
    assert out.name == f"{Path(name).stem}_PDF.pdf"
    assert expect in pdf_text(out)


def test_doc_to_pdf_encrypted(api, docs):
    err = fail(api, "doc_to_pdf", [docs / "암호 걸린 계획서.docx"])
    assert err["code"] == "encrypted" and err["params"]["name"] == "암호 걸린 계획서.docx"


def test_missing_engines_lists_sizes(monkeypatch, api):
    monkeypatch.setattr(engines, "find", lambda e: None)
    monkeypatch.setattr(hwp, "hancom_available", lambda: False)
    names = [m["id"] for m in api.missing_engines("doc_to_pdf", {})]
    assert names == ["java", "libreoffice", "h2orestart"]
    assert [m["id"] for m in api.missing_engines("hwp_convert", {"target": "txt"})] == ["java"]
    assert api.missing_engines("pdf_edit", {}) == []


# ---------- 한글: 실제 한컴 고품질 모드(한글이 깔린 PC에서만) ----------

need_hancom = pytest.mark.skipif(not hwp.hancom_available(), reason="한컴오피스 한글 없음")


@need_hancom
@pytest.mark.parametrize("target", ["pdf", "hwpx", "txt"])
def test_real_hancom_mode(api, docs, target):
    assert api.hwp_mode() == {"mode": "hancom"}
    [out] = ok(api, "hwp_convert", [docs / "표 예제.hwp"], {"target": target})
    assert out.name == f"표 예제_변환.{target}" and out.stat().st_size > 0
    if target == "pdf":
        assert "ABC" in pdf_text(out)
    if target == "hwpx":
        assert hwp.inspect(out)["kind"] == "hwpx"


@need_hancom
@need_office
def test_real_hancom_docx_falls_back_when_unsupported(api, docs):
    """한글 버전에 따라 Word 저장이 안 되면 기본 모드로 잇고 결과에 알린다."""
    from docx import Document

    api.clear_finished()
    [job] = api.run_tool("hwp_convert", [str(docs / "표 예제.hwp")], {"target": "docx"})
    assert api._queue.wait_all(300)
    job = api.list_jobs()[0]
    assert job["state"] == "done", job["error"]
    Document(job["outputs"][0])  # 열리는 DOCX
    assert job["note"] in (None, {"code": "hwp_docx_basic", "params": {}})
