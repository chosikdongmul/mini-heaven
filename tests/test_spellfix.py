"""맞춤법 교정(neospike-ko-gec, onnxruntime): 원본(PyTorch)과 같은 결과, 바뀐 곳 묶기, 화면 API(진행률·취소·저장)."""

from __future__ import annotations

import json
import struct
import threading
from pathlib import Path

import pytest

from app.api import Api
from app.core import engines, spellfix
from app.core.spellfix import model

FIX = Path(__file__).parent / "fixtures" / "spellfix" / "reference.json"
need_model = pytest.mark.skipif(engines.find("model_spellfix") is None, reason="맞춤법 모델 없음(엔진 받기)")


# ---------- 모델 없이 ----------

@pytest.mark.parametrize("before, after, want", [
    ("오늘 저녁에 같이 먹을수 있어?", "오늘 저녁에 같이 먹을 수 있어?", [("먹을수", "먹을 수", "space")]),
    ("그거 내가 할께요 집에왔다", "그거 내가 할게요 집에 왔다", [("할께요", "할게요", "spell"), ("집에왔다", "집에 왔다", "space")]),
    ("몆시간 하다 관둔사람", "몇 시간 하다 관둔 사람", [("몆시간", "몇 시간", "spell"), ("관둔사람", "관둔 사람", "space")]),
    ("집에 왔다", "집에왔다", [("집에 왔다", "집에왔다", "space")]),
    ("첫 줄\n둘째 줄 먹을수", "첫 줄\n둘째 줄 먹을 수", [("먹을수", "먹을 수", "space")]),
    ("그대로예요", "그대로예요", []),
    # 띄어쓰기를 아예 안 한 글: 한 덩어리가 아니라 고친 어절마다(앞 공백은 뒤 어절에)
    ("안녕하세요저는홍길동이고띠어쓰기를안함니다", "안녕하세요 저는 홍길동이고 띠어쓰기를 안 합니다",
     [("저는", " 저는", "space"), ("홍길동이고", " 홍길동이고", "space"), ("띠어쓰기를", " 띠어쓰기를", "space"),
      ("안", " 안", "space"), ("함니다", " 합니다", "spell")]),
    ("몆시간하다결국", "몇 시간 하다 결국", [("몆", "몇", "spell"), ("시간", " 시간", "space"), ("하다", " 하다", "space"),
                                         ("결국", " 결국", "space")]),
])
def test_changes_grouped_by_word(before, after, want):
    got = spellfix.changes(before, after)
    assert [(c["before"], c["after"], c["kind"]) for c in got] == want
    for c in got:
        assert before[c["start"]:c["end"]] == c["before"]  # 원문 위치가 맞다
    assert spellfix.apply(before, got) == after
    for k in range(len(got)):  # 하나만 빼고 받아들여도 그 한 곳만 원래대로
        rest = spellfix.apply(before, got[:k] + got[k + 1:])
        assert rest != after and got[k]["before"] in rest


def test_chunk_plan():
    assert model.plan_chunks(20) == [32]
    assert model.plan_chunks(40) == [32, 16]
    assert model.plan_chunks(64) == [64]
    assert model.plan_chunks(150) == [64, 64, 32]
    assert all(sum(model.plan_chunks(t)) >= t for t in range(1, 400))


def test_templates_have_no_weights_and_match_model_names():
    info = json.loads((model.FOLDER / "neospike_step.json").read_text(encoding="utf-8"))
    assert info["chunks"] == [16, 32, 64] and len(info["weights"]) == 258
    for c in info["chunks"]:
        assert (model.FOLDER / f"neospike_step{c}.onnx").stat().st_size < 2_000_000  # 가중치는 안 들어 있음
    assert (model.FOLDER / "LICENSE").is_file() and (model.FOLDER / "NOTICE").is_file()
    path = engines.find("model_spellfix")
    if path is None:
        pytest.skip("맞춤법 모델 없음")
    with open(path, "rb") as f:
        head = json.loads(f.read(struct.unpack("<Q", f.read(8))[0]))
    for w in info["weights"].values():
        assert head[w["key"]]["shape"] == w["shape"]


# ---------- 모델로 ----------

@need_model
def test_same_as_original_pytorch():
    """원본 check.py(PyTorch)가 낸 교정과 글자 하나까지 같다"""
    from app.core.spellfix import neospike

    ref = {k: v for k, v in json.loads(FIX.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    ck = spellfix._load()
    got = neospike.correct_lines(ck, [v["wrong"] for v in ref.values()])
    diffs = [(v["wrong"], v["original_output"], g[0]) for v, g in zip(ref.values(), got) if g[0] != v["original_output"]]
    assert not diffs, diffs


@need_model
def test_correct_text_keeps_lines_and_reports_progress():
    text = "그거 내가 할께요 집에왔다\r\n\r\n오늘 저녁에 같이 먹을수 있어?\n"
    seen = []
    r = spellfix.correct(text, on_progress=lambda d, n: seen.append((d, n)))
    assert r["text"] == "그거 내가 할게요 집에 왔다\r\n\r\n오늘 저녁에 같이 먹을 수 있어?\n"  # 줄바꿈 그대로
    assert seen[-1] == (2, 2)
    assert [c["after"] for c in r["changes"]] == ["할게요", "집에 왔다", "먹을 수"]
    assert spellfix.apply(text, r["changes"]) == r["text"]


@need_model
def test_api_check_cancel_and_save(tmp_path):
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(tmp_path)})
    assert api.spell_check("   ") == {"error": "spell_empty"}
    assert api.spell_check("가" * (spellfix.MAX_CHARS + 1)) == {"error": "spell_too_long"}
    events = []
    api._events.subscribe(lambda kind, payload: kind == "spell_progress" and events.append(payload))
    r = api.spell_check("그거 내가 할께요")
    assert r["text"] == "그거 내가 할게요" and r["changes"][0]["kind"] == "spell"
    assert events == [{"done": 1, "total": 1}]  # 화면 진행률

    # 긴 글을 고치는 도중에 그만하기 → 다음 묶음 전에 멈춤
    long_text = "\n".join(["오늘 저녁에 같이 먹을수 있어?"] * 80)
    box = {}
    worker = threading.Thread(target=lambda: box.setdefault("r", api.spell_check(long_text)))
    worker.start()
    threading.Timer(0.5, api.spell_cancel).start()
    worker.join(120)
    assert box["r"] == {"error": "canceled"}

    saved = Path(api.spell_save("고친 글이에요\n둘째 줄", None)["path"])
    assert saved.parent == tmp_path and saved.name == "맞춤법 교정 - 고친 글이에요 둘째 줄.txt"
    assert saved.read_text(encoding="utf-8") == "고친 글이에요\n둘째 줄"
    src = tmp_path / "자기소개서 📝.txt"
    src.write_text("원문", encoding="utf-8")
    again = Path(api.spell_save("고친 글", str(src))["path"])
    assert again.name == "자기소개서 📝_교정.txt"


def test_every_app_module_compiles():
    """시험에서 불러오지 않는 모듈(설치본 자체 점검 app/selftest.py 등)도 문법 오류가 없어야 한다"""
    import py_compile

    root = Path(__file__).resolve().parents[1] / "app"
    bad = []
    for f in root.rglob("*.py"):
        try:
            py_compile.compile(str(f), doraise=True, cfile=str(Path(__file__).parent / ".pyc-check"))
        except py_compile.PyCompileError as exc:
            bad.append(str(exc))
    (Path(__file__).parent / ".pyc-check").unlink(missing_ok=True)
    assert not bad, bad
    import app.selftest  # noqa: F401  불러오기까지


@need_model
@pytest.mark.parametrize("wrong, right", [
    ("안녕하세요저는홍길동이고띠어쓰기를안함니다", "안녕하세요 저는 홍길동이고 띄어쓰기를 안 합니다"),
    ("어떻해 해야 할지 모르겠어요", "어떻게 해야 할지 모르겠어요"),
    ("이걸 어떻해?", "이걸 어떡해?"),
    ("깨끗히 청소하고 설겆이도 했어요", "깨끗이 청소하고 설거지도 했어요"),
    ("오늘 김치찌게를 먹었어요", "오늘 김치찌개를 먹었어요"),
    ("어떻해 나 지갑 잃어버렸어.", "어떻해 나 지갑 잃어버렸어."),   # 어떻게·어떡해 어느 쪽인지 모르면 그대로(잘못 고치지 않음)
    ("띄어쓰기를 잘 해야 해요", "띄어쓰기를 잘 해야 해요"),
])
def test_extra_patterns_fix_common_words(wrong, right):
    assert spellfix.correct(wrong)["text"] == right


def test_extra_patterns_file():
    pats = spellfix.extra_patterns()
    assert ("띠어쓰기", "띄어쓰기", spellfix.EXTRA_LOG2P) in pats
    assert all(w != r and w and r for w, r, _ in pats)
    assert len({w for w, _, _ in pats}) == len(pats)  # 같은 틀린 꼴이 두 번 나오지 않게
