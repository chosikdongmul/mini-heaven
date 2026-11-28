"""맞춤법·띄어쓰기 교정 — 내 PC 안에서(인터넷으로 글을 보내지 않음).

모델: neospike-ko-gec (skywood, Apache-2.0). 바이트 언어 모델이 고친 후보 문장들 가운데 가장 자연스러운 것을 고른다.
띄어쓰기·흔한 맞춤법 실수(할께요→할게요)·자모 오타(몆→몇)를 고치고, 조사(을/를)·문장부호는 건드리지 않는다.
- model.py: 구조 틀(ONNX)에 공식 가중치를 채워 onnxruntime 으로 돌린다(PyTorch 없이)
- neospike.py: 원본 check.py 의 후보·빔·되돌림 규칙 그대로(scripts/vendor_neospike.py 로 들여옴)
- 여기: 줄 묶음마다 진행률·취소, 바뀐 곳을 어절 단위로 묶어 화면에 넘김
"""

from __future__ import annotations

import difflib
import re
import threading
from typing import Callable

from .. import engines, paths

MAX_CHARS = 20000
BATCH_LINES = 16

_checker = None
_lock = threading.Lock()


class Canceled(Exception):
    pass


def _load():
    global _checker
    if _checker is None:
        from . import neospike

        weights = engines.require("model_spellfix")
        neospike.PATTERNS = str(weights.parent / "check_patterns.tsv")
        _checker = neospike.make_checker(str(weights))
        _checker.gen.pats.extend(extra_patterns())
    return _checker


EXTRA = paths.ROOT / "vendor" / "spellfix" / "extra_patterns.tsv"
TAB = chr(9)
EXTRA_LOG2P = -1.0   # 앱이 더한 패턴의 무게: 벌점 1비트(원본 패턴 벌점의 하한과 같음) — 고친 문장이 그만큼 더 자연스러워야 바뀐다


def extra_patterns() -> list[tuple[str, str, float]]:
    """원본 패턴표에 없는 흔한 틀린 낱말(띠어쓰기→띄어쓰기, 어떻해→어떻게 …). 후보로만 들어간다."""
    out = []
    for line in EXTRA.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            wrong, right = line.split(TAB)[:2]
            out.append((wrong, right, EXTRA_LOG2P))
    return out


def changes(before: str, after: str) -> list[dict]:
    """바뀐 곳을 어절(띄어 쓴 덩어리) 단위로 묶는다: [{start, end, before, after, kind}] (start·end 는 원문 위치).
    '먹을수 있어' → '먹을 수 있어' 는 '먹을수' → '먹을 수' 하나로 보인다."""
    out: list[dict] = []
    offset = 0
    for line_a, line_b in zip(before.split("\n"), after.split("\n"), strict=False):
        out += [dict(c, start=c["start"] + offset, end=c["end"] + offset) for c in _line_changes(line_a, line_b)]
        offset += len(line_a) + 1
    return out


def _line_changes(a: str, b: str) -> list[dict]:
    if a == b:
        return []
    ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
    spans: list[list[int]] = []
    for _, i1, i2, j1, j2 in ops:
        # 왼쪽으로 어절 처음까지(같은 글자만 지나므로 원문·고친 글 위치가 함께 움직인다)
        while i1 > 0 and not a[i1 - 1].isspace():
            if spans and spans[-1][1] >= i1:
                break
            i1, j1 = i1 - 1, j1 - 1
        if spans and spans[-1][1] >= i1:      # 앞 덩어리와 이어지면 합친다
            prev = spans.pop()
            i1, j1 = prev[0], prev[2]
        spans.append([i1, i2, j1, j2])
    # 오른쪽으로 어절 끝까지(다음 덩어리에 닿으면 합친다)
    merged: list[list[int]] = []
    k = 0
    while k < len(spans):
        i1, i2, j1, j2 = spans[k]
        k += 1
        while True:
            nxt = spans[k][0] if k < len(spans) else len(a) + 1
            if i2 < len(a) and not a[i2].isspace() and i2 < nxt:
                i2, j2 = i2 + 1, j2 + 1
                continue
            if i2 >= nxt:                     # 다음 덩어리와 붙음
                i2, j2 = spans[k][1], spans[k][3]
                k += 1
                continue
            break
        merged.append([i1, i2, j1, j2])
    result = []
    for i1, i2, j1, j2 in merged:
        for u1, u2, v1, v2 in _split_long(a[i1:i2], b[j1:j2]):
            x, y = a[i1 + u1:i1 + u2], b[j1 + v1:j1 + v2]
            kind = "space" if x.replace(" ", "") == y.replace(" ", "") else "spell"
            result.append({"start": i1 + u1, "end": i1 + u2, "before": x, "after": y, "kind": kind})
    return result


def _split_long(x: str, y: str) -> list[tuple[int, int, int, int]]:
    """한 덩어리가 고친 글에서 세 어절 이상이 되면(띄어쓰기를 아예 안 한 글) 고친 어절마다 나눈다.
    '안녕하세요저는홍길동이고' → '저는'·'홍길동이고' 를 따로(앞 공백은 뒤 어절에 붙임). 안 바뀐 어절은 뺀다.
    반환: 덩어리 안 위치 (원문 시작, 원문 끝, 고친 글 시작, 고친 글 끝)"""
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", y)]
    if len(words) <= 2:
        return [(0, len(x), 0, len(y))]
    xs = [k for k, ch in enumerate(x) if not ch.isspace()]   # 공백 뺀 글자 → 원래 위치
    xn = "".join(x[k] for k in xs)
    yn = "".join(ch for ch in y if not ch.isspace())
    ops = difflib.SequenceMatcher(None, xn, yn, autojunk=False).get_opcodes()

    def to_x(q: int) -> int:
        """고친 글(공백 뺀) q 번째 글자 앞 → 원문 위치"""
        for tag, i1, i2, j1, j2 in ops:
            if j1 <= q < j2 or (q == j2 == len(yn)):
                n = i1 + (q - j1 if tag == "equal" else min(q - j1, i2 - i1))
                return xs[n] if n < len(xs) else len(x)
        return len(x)

    starts, count = [], 0                                    # 어절마다 공백 뺀 글자 수 누적
    for s0, e0 in words:
        starts.append(count)
        count += e0 - s0
    out = []
    for k, (s0, e0) in enumerate(words):
        last = k == len(words) - 1
        u1 = 0 if k == 0 else to_x(starts[k])
        u2 = len(x) if last else to_x(starts[k + 1])
        v1 = 0 if k == 0 else words[k - 1][1]
        v2 = len(y) if last else e0
        if x[u1:u2] != y[v1:v2]:
            out.append((u1, u2, v1, v2))
    return out


def apply(text: str, picked: list[dict]) -> str:
    """원문에 고른 바뀜만 넣는다(겹치지 않는 원문 위치 기준)."""
    out, pos = [], 0
    for c in sorted(picked, key=lambda c: c["start"]):
        out.append(text[pos:c["start"]])
        out.append(c["after"])
        pos = c["end"]
    out.append(text[pos:])
    return "".join(out)


def correct(text: str, on_progress: Callable[[int, int], None] | None = None,
            cancelled: Callable[[], bool] | None = None) -> dict:
    """{text: 고친 글, changes: 바뀐 곳}. 줄(16줄씩)마다 진행률을 알리고 취소를 본다."""
    from . import neospike

    with _lock:
        ck = _load()
        ck.set_document(text)                 # 글 안에서 되풀이되는 어절(이름 등)은 글자를 바꾸지 않음
        pieces = neospike._text_lines(text)
        bodies = [pieces[k] for k in range(0, len(pieces), 2)]
        todo = [i for i, body in enumerate(bodies) if body.strip()]
        fixed = list(bodies)
        for s in range(0, len(todo), BATCH_LINES):
            if cancelled and cancelled():
                raise Canceled()
            part = todo[s:s + BATCH_LINES]
            for i, (line, _edits) in zip(part, neospike.correct_lines(ck, [bodies[i] for i in part]), strict=True):
                fixed[i] = line
            if on_progress:
                on_progress(min(len(todo), s + BATCH_LINES), len(todo))
        for k, line in enumerate(fixed):
            pieces[2 * k] = line
        new = "".join(pieces)
    return {"text": new, "changes": changes(text, new)}
