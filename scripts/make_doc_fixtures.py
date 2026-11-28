"""tests/fixtures/docs 의 문서 샘플을 만든다(직접 만든 내용, 저작권 문제 없음).

    python scripts/make_doc_fixtures.py

HWP·HWPX 샘플은 hwplib·hwpxlib 저장소의 시험 파일(Apache-2.0)을 받아 둔 것이다
(LICENSE-hwplib-samples.txt). 여기서는 그 HWP로 '암호 걸린 HWP'만 만든다.
개발 의존성: python-docx, openpyxl, python-pptx, msoffcrypto-tool, olefile, pymupdf
"""

from __future__ import annotations

import io
import shutil
import struct
from pathlib import Path

import olefile
import pymupdf

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "docs"
FONT = Path(r"C:\Windows\Fonts\malgun.ttf")


def docx() -> None:
    from docx import Document

    d = Document()
    d.add_heading("가족 여행 계획서", level=1)
    d.add_paragraph("이번 여름에는 강릉으로 2박 3일 여행을 갑니다. 아래 표에 일정을 정리했어요. 🌊")
    table = d.add_table(rows=4, cols=3)
    table.style = "Table Grid"
    rows = [("날짜", "장소", "할 일"), ("1일", "경포대", "바다 구경"), ("2일", "안목해변", "카페 거리"), ("3일", "주문진", "회 먹기")]
    for r, values in enumerate(rows):
        for c, v in enumerate(values):
            table.cell(r, c).text = v
    d.add_paragraph("준비물: 수영복, 선크림, 모자")
    d.save(OUT / "여행 계획서.docx")


def xlsx() -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "11월"
    ws.append(["날짜", "항목", "금액"])
    for row in [("11/1", "장보기", 52000), ("11/3", "교통비", 15000), ("11/7", "외식", 38000)]:
        ws.append(row)
    ws.append(["", "합계", "=SUM(C2:C4)"])
    wb.save(OUT / "가계부 11월.xlsx")


def pptx() -> None:
    from pptx import Presentation

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "동네 모임 안내"
    s1.placeholders[1].text = "12월 첫째 주 토요일"
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "준비할 것"
    s2.placeholders[1].text = "간식\n돗자리\n보드게임"
    prs.save(OUT / "모임 안내 발표.pptx")


def pdf() -> None:
    doc = pymupdf.open()
    for n, text in enumerate(["첫째 쪽: 안녕하세요.", "둘째 쪽: 미니프로그램천국 시험 문서입니다.", "셋째 쪽: 끝."], 1):
        page = doc.new_page(width=595, height=842)
        page.insert_font(fontname="malgun", fontfile=str(FONT))
        page.insert_text((72, 100), f"{n}쪽", fontname="malgun", fontsize=28)
        page.insert_text((72, 160), text, fontname="malgun", fontsize=16)
    doc.subset_fonts()  # 쓰인 글자만 넣어서 작게
    doc.save(OUT / "안내문 3쪽.pdf", garbage=4, deflate=True)
    # 암호(1234)가 걸린 PDF
    doc.save(OUT / "암호 걸린 안내문.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="1234",
             garbage=4, deflate=True)


def encrypted_docx() -> None:
    from msoffcrypto.format.ooxml import OOXMLFile

    src = io.BytesIO((OUT / "여행 계획서.docx").read_bytes())
    out = io.BytesIO()
    OOXMLFile(src).encrypt("1234", out)
    (OUT / "암호 걸린 계획서.docx").write_bytes(out.getvalue())


def encrypted_hwp() -> None:
    """FileHeader의 '암호 설정' 비트(속성 1번 비트)만 켠 HWP. 내용은 원래 그대로라 열면 안 되는 파일이다."""
    target = OUT / "암호 걸린 표.hwp"
    shutil.copy2(OUT / "표 예제.hwp", target)
    with olefile.OleFileIO(str(target), write_mode=True) as ole:
        header = bytearray(ole.openstream("FileHeader").read())
        props = struct.unpack_from("<I", header, 36)[0] | 0b10
        struct.pack_into("<I", header, 36, props)
        ole.write_stream("FileHeader", bytes(header))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    docx()
    xlsx()
    pptx()
    pdf()
    encrypted_docx()
    encrypted_hwp()
    for f in sorted(OUT.iterdir()):
        print(f"{f.name}: {f.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
