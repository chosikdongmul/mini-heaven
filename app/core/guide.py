"""앱 안 '사용 설명서': guide/guide.md(사람이 고치는 글)를 읽어 화면이 그리기 쉬운 묶음으로 나눈다.

글 쓰는 법은 guide.md 맨 위 안내에 있다. 화면(TS)에는 글이 들어가지 않고, 매번 이 파일에서 읽는다
(개발 중에는 글을 고치고 설명서를 다시 열면 바로 바뀐다).
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from . import paths

IMAGE_TYPES = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
_INLINE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")
_STEP = re.compile(r"^\d+[.)]\s+")
_KEY = re.compile(r"^(그림 설명|그림|도구|부제)\s*:\s*(.*)$")


def guide_dir() -> Path:
    return paths.ROOT / "guide"


def spans(text: str) -> list[dict[str, Any]]:
    """**굵게**, `단축키` 를 조각으로. 조각: {"t": 글, "b": 굵게?, "k": 단축키?}"""
    out: list[dict[str, Any]] = []
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            out.append({"t": text[pos:m.start()]})
        out.append({"t": m.group(1), "b": True} if m.group(1) is not None else {"t": m.group(2), "k": True})
        pos = m.end()
    if pos < len(text):
        out.append({"t": text[pos:]})
    return out


def _strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def parse(text: str, tool_names: dict[str, str] | None = None, images: set[str] | None = None) -> dict[str, Any]:
    """글 → {title, intro, sections[{id, name, subtitle, blocks, items[{title, images, caption, tool, blocks}]}], footer, problems}

    tool_names: 도구 이름(또는 id) → id. images: img 폴더에 있는 파일 이름. 주면 없는 것을 problems 에 적는다.
    """
    guide: dict[str, Any] = {"title": "", "intro": [], "sections": [], "footer": [], "problems": []}
    lookup = {_norm(k): v for k, v in (tool_names or {}).items()}
    blocks: list = guide["intro"]
    section: dict | None = None
    item: dict | None = None
    in_footer = False

    def add(block: dict) -> None:
        # 이어지는 순서·점 목록은 한 목록으로
        if blocks and blocks[-1]["type"] == block["type"] and block["type"] in ("steps", "list"):
            blocks[-1]["items"] += block["items"]
        else:
            blocks.append(block)

    for n, raw in enumerate(_strip_comments(text.lstrip("﻿")).splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if in_footer:
            guide["footer"].append({"type": "p", "spans": spans(line)})
            continue
        if re.fullmatch(r"-{3,}", line):
            in_footer = True
            continue
        if line.startswith("### "):
            if section is None:  # 묶음 없이 시작한 기능 칸은 이름 없는 묶음에
                section = _new_section(guide, "")
            item = {"title": line[4:].strip(), "images": [], "caption": "", "tool": None, "blocks": []}
            section["items"].append(item)
            blocks = item["blocks"]
            continue
        if line.startswith("## "):
            section = _new_section(guide, line[3:].strip())
            item = None
            blocks = section["blocks"]
            continue
        if line.startswith("# "):
            guide["title"] = line[2:].strip()
            continue
        key = _KEY.match(line)
        if key:
            name, value = key.group(1), key.group(2).strip()
            if name == "부제" and section is not None and item is None:
                section["subtitle"] = value
                continue
            if name in ("그림", "그림 설명", "도구") and item is not None:
                if name == "그림":
                    for img in (x.strip() for x in value.split(",")):
                        if not img:
                            continue
                        item["images"].append(img)
                        if images is not None and img not in images:
                            guide["problems"].append({"code": "image_missing", "name": img, "line": n})
                elif name == "그림 설명":
                    item["caption"] = value
                else:
                    tool = lookup.get(_norm(value))
                    item["tool"] = tool
                    if tool is None and tool_names is not None:
                        guide["problems"].append({"code": "tool_missing", "name": value, "line": n})
                continue
        if _STEP.match(line):
            add({"type": "steps", "items": [spans(_STEP.sub("", line))]})
        elif line.startswith(("- ", "* ", "· ")):
            add({"type": "list", "items": [spans(line[2:].strip())]})
        elif line.startswith(">"):
            body = line.lstrip(">").strip()
            label, sep, rest = body.partition(":")
            if sep and 0 < len(label.strip()) <= 20:
                add({"type": "tip", "label": label.strip(), "spans": spans(rest.strip())})
            else:
                add({"type": "tip", "label": "", "spans": spans(body)})
        else:
            add({"type": "p", "spans": spans(line)})
    return guide


def _new_section(guide: dict, name: str) -> dict:
    section = {"id": f"s{len(guide['sections']) + 1}", "name": name, "subtitle": "", "blocks": [], "items": []}
    guide["sections"].append(section)
    return section


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def image_names(folder: Path | None = None) -> set[str]:
    folder = (folder or guide_dir()) / "img"
    return {p.name for p in folder.iterdir() if p.suffix.lower() in IMAGE_TYPES} if folder.is_dir() else set()


def load(tools: list[dict] | None = None, folder: Path | None = None) -> dict[str, Any] | None:
    """설명서 글을 읽어 나눈다. 파일이 없으면 None."""
    folder = folder or guide_dir()
    file = folder / "guide.md"
    if not file.is_file():
        return None
    names: dict[str, str] | None = None
    if tools is not None:
        names = {}
        for m in tools:
            names[m["id"]] = m["id"]
            names[m["name"]] = m["id"]
    return parse(file.read_text(encoding="utf-8-sig"), names, image_names(folder))


def image(name: str, folder: Path | None = None) -> str | None:
    """img 폴더 안 그림 하나를 data URL 로. 폴더 밖이나 그림이 아닌 파일은 읽지 않는다."""
    base = (folder or guide_dir()) / "img"
    file = base / Path(name).name
    if Path(name).name != name or file.suffix.lower() not in IMAGE_TYPES or not file.is_file():
        return None
    mime = IMAGE_TYPES[file.suffix.lower()]
    return f"data:{mime};base64,{base64.b64encode(file.read_bytes()).decode('ascii')}"


# --- 문서로 보기: 같은 글로 그림까지 한 파일에 담은 HTML(브라우저로 열고, 남에게 보내도 됨) ---

DOC_NAME = "사용 설명서.html"


def _esc(text: str) -> str:
    import html

    return html.escape(text, quote=True)


def _spans_html(items: list[dict]) -> str:
    out = []
    for s in items:
        text = _esc(s["t"])
        out.append(f"<kbd>{text}</kbd>" if s.get("k") else f"<strong>{text}</strong>" if s.get("b") else text)
    return "".join(out)


def _blocks_html(blocks: list[dict]) -> str:
    out = []
    for b in blocks:
        if b["type"] == "p":
            out.append(f"<p>{_spans_html(b['spans'])}</p>")
        elif b["type"] == "tip":
            label = f'<strong class="tip-label">{_esc(b["label"])}</strong> ' if b["label"] else ""
            out.append(f'<p class="tip">{label}{_spans_html(b["spans"])}</p>')
        else:
            tag, cls = ("ol", "steps") if b["type"] == "steps" else ("ul", "list")
            lis = "".join(f"<li>{_spans_html(i)}</li>" for i in b["items"])
            out.append(f'<{tag} class="{cls}">{lis}</{tag}>')
    return "\n".join(out)


def _section_html(s: dict, folder: Path | None) -> str:
    head = ""
    if s["name"] or s["subtitle"] or s["blocks"]:
        tag = f'<span class="tag">{_esc(s["name"])}</span>' if s["name"] else ""
        sub = f"<h2>{_esc(s['subtitle'])}</h2>" if s["subtitle"] else ""
        head = f"<header>{tag}{sub}{_blocks_html(s['blocks'])}</header>"
    items = []
    for it in s["items"]:
        main, _, sub = it["title"].partition(" — ")
        title = _esc(main) + (f' <span class="sub">— {_esc(sub)}</span>' if sub else "")
        figure = ""
        if it["images"]:
            imgs = "".join(f'<img src="{image(n, folder) or ""}" alt="{_esc(main)}" loading="lazy">' for n in it["images"])
            cap = f"<figcaption>{_esc(it['caption'])}</figcaption>" if it["caption"] else ""
            figure = f"<figure>{imgs}{cap}</figure>"
        cls = "item" if figure else "item solo"
        items.append(f'<article class="{cls}">{figure}<div class="text"><h3>{title}</h3>{_blocks_html(it["blocks"])}</div></article>')
    return f'<section id="{s["id"]}">{head}{"".join(items)}</section>'


_DOC_CSS = """
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: var(--font); font-size: 16px; line-height: 1.7; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 48px 24px 80px; display: grid; gap: 32px; }
h1 { font-size: 32px; margin: 0; letter-spacing: -0.02em; }
h2 { font-size: 24px; margin: 0; }
h3 { font-size: 19px; margin: 0; }
p { margin: 0; }
.intro { display: grid; gap: 12px; max-width: 68ch; }
nav { display: flex; flex-wrap: wrap; gap: 8px; padding: 14px 0; border-block: 1px solid var(--border); }
nav a { padding: 5px 12px; border: 1px solid var(--border); border-radius: 999px; color: var(--text); text-decoration: none; font-size: 14px; background: var(--card); }
nav a:hover { border-color: var(--accent); color: var(--accent-text); }
section { display: grid; gap: 32px; padding-top: 24px; }
section > header { display: grid; gap: 6px; max-width: 68ch; }
.tag { font-size: 13px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent-text); }
.item { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 28px; align-items: start; }
.item.solo { grid-template-columns: minmax(0, 1fr); }
@media (max-width: 860px) { .item { grid-template-columns: minmax(0, 1fr); gap: 14px; } }
figure { margin: 0; display: grid; gap: 10px; }
figure img { display: block; width: 100%; height: auto; border: 1px solid var(--border); border-radius: 12px; box-shadow: 0 4px 16px var(--shadow); cursor: zoom-in; }
figcaption { font-size: 13px; color: var(--muted); }
.text { display: grid; gap: 12px; min-width: 0; }
.sub { color: var(--muted); font-weight: 400; }
.steps, .list { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }
.steps { counter-reset: s; }
.steps li { counter-increment: s; display: grid; grid-template-columns: 24px 1fr; gap: 10px; }
.steps li::before { content: counter(s); width: 24px; height: 24px; margin-top: 2px; border-radius: 50%; background: var(--accent); color: var(--on-accent); display: grid; place-items: center; font-size: 12px; font-weight: 700; line-height: 1; }
.list li { display: grid; grid-template-columns: 14px 1fr; gap: 6px; }
.list li::before { content: "·"; font-weight: 700; color: var(--muted); }
.tip { border-left: 3px solid var(--accent); background: var(--accent-soft); padding: 10px 14px; border-radius: 0 8px 8px 0; font-size: 15px; }
.tip-label { color: var(--accent-text); margin-right: 4px; }
kbd { font-family: inherit; font-size: 0.86em; border: 1px solid var(--border-strong); border-bottom-width: 2px; border-radius: 5px; padding: 0 6px; background: var(--card); }
footer { display: grid; gap: 4px; padding-top: 20px; border-top: 1px solid var(--border); color: var(--muted); font-size: 13px; }
dialog { border: 0; padding: 0; background: transparent; max-width: 96vw; max-height: 96vh; }
dialog::backdrop { background: var(--scrim); }
dialog img { display: block; max-width: 96vw; max-height: 94vh; border-radius: 12px; cursor: zoom-out; }
@media print { nav, dialog { display: none; } .item { break-inside: avoid; } }
"""

_DOC_JS = """
const d = document.getElementById("zoom");
document.querySelectorAll("figure img").forEach((img) => img.addEventListener("click", () => { d.querySelector("img").src = img.src; d.showModal(); }));
d.addEventListener("click", () => d.close());
"""


def to_html(guide: dict, folder: Path | None = None) -> str:
    """설명서를 한 파일짜리 HTML 로(그림도 안에 담음). 색은 앱 기본 테마, 라이트·다크는 윈도우 설정을 따른다."""
    from . import assets

    th = assets.themes()
    acc = th["accents"]["sky"]

    def tokens(theme: dict, accent: dict) -> str:
        c = theme["color"]
        pairs = {"bg": c["bg"], "card": c["card"], "text": c["text"], "muted": c["textMuted"], "border": c["border"],
                 "border-strong": c["borderStrong"], "shadow": c["shadow"], "scrim": c["scrim"], "accent": accent["accent"],
                 "on-accent": accent["onAccent"], "accent-text": accent["accentText"], "accent-soft": accent["accentSoft"]}
        return " ".join(f"--{k}: {v};" for k, v in pairs.items())

    toc = "".join(f'<a href="#{s["id"]}">{_esc(s["name"])}</a>' for s in guide["sections"] if s["name"])
    body = "\n".join(_section_html(s, folder) for s in guide["sections"])
    footer = f"<footer>{_blocks_html(guide['footer'])}</footer>" if guide["footer"] else ""
    return "\n".join([
        "<!doctype html>",
        '<html lang="ko">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(guide['title'])}</title>",
        "<style>",
        f":root {{ {tokens(th['light'], acc['light'])} --font: {th['light']['font']['family']}; color-scheme: light dark; }}",
        f"@media (prefers-color-scheme: dark) {{ :root {{ {tokens(th['dark'], acc['dark'])} }} }}",
        _DOC_CSS,
        "</style>",
        "</head>",
        "<body>",
        '<div class="wrap">',
        f'<header class="intro"><h1>{_esc(guide["title"])}</h1>{_blocks_html(guide["intro"])}</header>',
        f"<nav>{toc}</nav>" if toc else "",
        body,
        footer,
        "</div>",
        '<dialog id="zoom"><img alt=""></dialog>',
        f"<script>{_DOC_JS}</script>",
        "</body>",
        "</html>",
    ])


def write_html(target: Path, tools: list[dict] | None = None, folder: Path | None = None) -> Path | None:
    """설명서 글을 읽어 target 에 HTML 문서로 저장. 글 파일이 없으면 None."""
    g = load(tools, folder)
    if g is None:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_html(g, folder), encoding="utf-8")
    return target
