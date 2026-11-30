"""사용 설명서(guide/guide.md): 글 나누기, 실제 글의 그림·도구 이름이 모두 맞는지, 그림 읽기 안전."""

from __future__ import annotations

from app.core import guide
from app.core.registry import Registry

SAMPLE = """<!-- 안내: 이 글은 화면에 안 나옴
## 가짜 묶음
-->
# 설명서
첫 문단이에요.
> 알아 두기: 처음 한 번만 받아요.

## 영상
부제: 간단한 편집
묶음 설명이에요.

### 자르기 — 구간 고르기
그림: a.webp, b.png
그림 설명: 그림 아래 글
도구: 자르기
1. 파일을 넣어요.
2. **[실행]**을 눌러요.
- 점 하나
- 점 둘
> 단축키: `Space` 재생
> 콜론 없는 상자

### 없는 것들
그림: 없음.webp
도구: 없는 도구

---
만든 사람
"""


def test_parse_structure():
    g = guide.parse(SAMPLE, {"자르기": "media_trim", "media_trim": "media_trim"}, {"a.webp", "b.png"})
    assert g["title"] == "설명서"
    assert [b["type"] for b in g["intro"]] == ["p", "tip"]
    assert g["intro"][1]["label"] == "알아 두기"
    assert [s["name"] for s in g["sections"]] == ["영상"]  # 주석 안의 ## 는 무시
    sec = g["sections"][0]
    assert sec["subtitle"] == "간단한 편집" and sec["blocks"][0]["spans"][0]["t"] == "묶음 설명이에요."
    item = sec["items"][0]
    assert item["title"] == "자르기 — 구간 고르기"
    assert item["images"] == ["a.webp", "b.png"] and item["caption"] == "그림 아래 글" and item["tool"] == "media_trim"
    types = [b["type"] for b in item["blocks"]]
    assert types == ["steps", "list", "tip", "tip"]
    assert len(item["blocks"][0]["items"]) == 2
    assert item["blocks"][0]["items"][1][0] == {"t": "[실행]", "b": True}
    assert item["blocks"][2]["label"] == "단축키" and item["blocks"][2]["spans"][0] == {"t": "Space", "k": True}
    assert item["blocks"][3]["label"] == ""
    assert g["footer"][0]["spans"][0]["t"] == "만든 사람"
    assert {(p["code"], p["name"]) for p in g["problems"]} == {("image_missing", "없음.webp"), ("tool_missing", "없는 도구")}


def test_tool_name_ignores_spaces():
    g = guide.parse("## a\n### b\n도구: 보컬 분리(MR 만들기)", {"보컬 분리 (MR 만들기)": "vocal_separate"})
    assert g["sections"][0]["items"][0]["tool"] == "vocal_separate"


def test_real_guide_has_no_problems():
    """저장소의 설명서: 적힌 그림은 모두 img 폴더에 있고, 도구 이름은 모두 실제 도구."""
    g = guide.load(Registry().manifests())
    assert g is not None
    assert g["problems"] == [], g["problems"]
    items = [i for s in g["sections"] for i in s["items"]]
    assert len(g["sections"]) >= 6 and len(items) >= 15
    assert all(i["images"] for i in items)
    for name in {n for i in items for n in i["images"]}:
        assert (guide.image(name) or "").startswith("data:image/"), name


def test_image_stays_in_folder(tmp_path):
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "ok.png").write_bytes(b"\x89PNG")
    (tmp_path / "secret.png").write_bytes(b"\x89PNG")
    (tmp_path / "img" / "notes.txt").write_text("x")
    assert guide.image("ok.png", tmp_path).startswith("data:image/png;base64,")
    assert guide.image("../secret.png", tmp_path) is None
    assert guide.image("..\\secret.png", tmp_path) is None
    assert guide.image("notes.txt", tmp_path) is None
    assert guide.image("없음.png", tmp_path) is None
    assert guide.load(folder=tmp_path) is None  # guide.md 가 없으면 None


def test_document_html(tmp_path):
    """문서로 보기: 한 파일에 글·그림·목차가 다 들어가고, 글 속 꺾쇠는 글자로 나온다."""
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "a.png").write_bytes(b"\x89PNG")
    (tmp_path / "guide.md").write_text("# 설명서 <b>\n## 묶음\n### 칸 — 부\n그림: a.png\n1. 하나\n> 팁: `Space`\n---\n끝", encoding="utf-8")
    out = guide.write_html(tmp_path / "out" / guide.DOC_NAME, folder=tmp_path)
    html = out.read_text(encoding="utf-8")
    assert "<title>설명서 &lt;b&gt;</title>" in html
    assert 'src="data:image/png;base64,' in html and '<a href="#s1">묶음</a>' in html
    assert '<ol class="steps"><li>하나</li></ol>' in html and "<kbd>Space</kbd>" in html
    assert '<span class="sub">— 부</span>' in html and "<footer><p>끝</p></footer>" in html
    assert "prefers-color-scheme: dark" in html


def test_real_document_builds(tmp_path):
    out = guide.write_html(tmp_path / guide.DOC_NAME, Registry().manifests())
    html = out.read_text(encoding="utf-8")
    assert html.count("<article") >= 15 and html.count("data:image/webp;base64,") >= 20


def test_api_guide_document_opens_file(tmp_path, monkeypatch):
    import os

    from app.api import Api

    monkeypatch.setenv("MINIHEAVEN_HOME", str(tmp_path))
    opened = []
    monkeypatch.setattr(os, "startfile", lambda p: opened.append(p), raising=False)
    path = Api().guide_document()
    assert path and opened and str(opened[0]) == path and path.endswith(guide.DOC_NAME)
