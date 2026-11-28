import json
from pathlib import Path

from app.core import paths
from app.core.registry import CATEGORIES, Registry, normalize_options

from conftest import make_file


def write_tool(folder: Path, manifest: dict, code: str = "def run(ctx, inputs, options):\n    pass\n") -> None:
    tool = folder / manifest["id"]
    tool.mkdir(parents=True)
    (tool / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (tool / "tool.py").write_text(code, encoding="utf-8")


def manifest(tool_id, **kw):
    base = {"id": tool_id, "name": tool_id, "category": "video", "inputs": ["video/*"], "multi": True,
            "engines": [], "tier": 1, "keywords": []}
    return {**base, **kw}


def test_eight_categories_in_plan_order():
    assert [c["name"] for c in CATEGORIES] == [
        "다운로드", "영상", "오디오", "문서 (PDF·한글)", "이미지·화면", "음성·자막", "파일 정리", "기타",
    ]


def test_real_tools_are_all_valid():
    reg = Registry()
    assert reg.errors == []
    assert "demo_wait" in reg.tools
    for tool in reg.tools.values():
        tool.load()  # tool.py 에 run 이 있는지


def test_new_folder_appears_without_code_change(tmp_path):
    write_tool(tmp_path, manifest("v_trim", name="자르기", order=1))
    write_tool(tmp_path, manifest("a_volume", category="audio", inputs=["audio/*"]))
    reg = Registry(tmp_path)
    assert [m["id"] for m in reg.manifests()] == ["v_trim", "a_volume"]  # 카테고리 순서대로
    assert reg.get("v_trim").manifest["batch"] == "each"  # 기본값이 채워짐


def test_broken_tool_is_skipped_not_fatal(tmp_path):
    write_tool(tmp_path, manifest("good"))
    write_tool(tmp_path, manifest("bad", category="nope"))
    (tmp_path / "noid").mkdir()
    (tmp_path / "noid" / "manifest.json").write_text("{", encoding="utf-8")
    reg = Registry(tmp_path)
    assert list(reg.tools) == ["good"]
    assert len(reg.errors) == 2


def test_folder_name_must_match_id(tmp_path):
    write_tool(tmp_path, manifest("x"))
    (tmp_path / "x").rename(tmp_path / "y")
    assert Registry(tmp_path).errors


def test_recommend_by_file_type(tmp_path):
    tools = tmp_path / "tools"
    write_tool(tools, manifest("trim", inputs=["video/*", "audio/*"]))
    write_tool(tools, manifest("concat", inputs=["video/*"], multi=True))
    write_tool(tools, manifest("hwp", category="document", inputs=[".hwp"], multi=False))
    write_tool(tools, manifest("demo", category="etc", inputs=["*/*"], tier=0))
    reg = Registry(tools)
    mp4 = make_file(tmp_path, "가족 여행.mp4")
    mp3 = make_file(tmp_path, "노래.mp3")
    hwp = make_file(tmp_path, "보고서.hwp")
    assert reg.recommend([str(mp4)]) == ["concat", "trim", "demo"]  # 시험 도구는 맨 뒤
    assert reg.recommend([str(mp3)]) == ["trim", "demo"]
    assert reg.recommend([str(hwp)]) == ["hwp", "demo"]
    assert reg.recommend([str(hwp), str(hwp)]) == ["demo"]  # 여러 개면 multi 도구만
    assert reg.recommend([]) == []


def test_normalize_options():
    m = {"options": [
        {"id": "n", "type": "number", "label": "n", "default": 10, "min": 1, "max": 20},
        {"id": "s", "type": "select", "label": "s", "default": "a", "choices": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]},
        {"id": "t", "type": "toggle", "label": "t", "default": False},
    ]}
    assert normalize_options(m, {}) == {"n": 10, "s": "a", "t": False}
    assert normalize_options(m, {"n": 999, "s": "zzz", "t": 1, "extra": 1}) == {"n": 20, "s": "a", "t": True}
    assert normalize_options(m, {"n": "abc"}) == {"n": 10, "s": "a", "t": False}
    assert normalize_options(m, {"n": 2.5})["n"] == 2.5


def test_tools_dir_is_inside_app():
    assert paths.TOOLS_DIR == paths.ROOT / "app" / "tools"
