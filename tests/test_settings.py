import json

import pytest

from app.core.settings import DEFAULTS, RECENT_MAX, Settings


def test_defaults_match_plan(isolated_home):
    s = Settings().all()
    assert s["theme"] == "system"
    assert s["accent"] == "theme"
    assert s["palette"] == "default" and s["font"] == "pretendard"
    assert s["character"] is True
    assert s["motion"] is True
    assert s["sound"] is False
    assert s["output_mode"] == "beside"


def test_saves_to_data_dir_and_reloads(isolated_home):
    Settings().update({"theme": "dark", "accent": "mint"})
    file = isolated_home / "settings.json"
    assert json.loads(file.read_text(encoding="utf-8"))["theme"] == "dark"
    assert Settings().get("accent") == "mint"


def test_rejects_bad_values(isolated_home):
    s = Settings()
    with pytest.raises(ValueError):
        s.update({"theme": "blue"})
    with pytest.raises(KeyError):
        s.update({"nope": 1})
    assert s.get("theme") == DEFAULTS["theme"]


def test_broken_file_falls_back_to_defaults(isolated_home):
    isolated_home.mkdir(parents=True, exist_ok=True)
    (isolated_home / "settings.json").write_text('{"theme": "neon", "accent": "pink", "x": 1', encoding="utf-8")
    assert Settings().all() == DEFAULTS
    (isolated_home / "settings.json").write_text('{"theme": "neon", "accent": "pink"}', encoding="utf-8")
    s = Settings().all()
    assert s["theme"] == "system" and s["accent"] == "pink"


def test_palette_and_font_must_exist(isolated_home):
    s = Settings()
    s.update({"palette": "kodachrome", "font": "lab", "accent": "theme"})
    assert Settings().get("palette") == "kodachrome" and Settings().get("font") == "lab"
    for patch in ({"palette": "nope"}, {"font": "comic-sans"}, {"accent": "gold"}):
        with pytest.raises(ValueError):
            s.update(patch)


def test_old_default_accent_follows_theme(isolated_home):
    """색 테마가 생기기 전 설정: 기본값이던 '하늘'은 테마 색으로, 직접 고른 다른 색은 그대로."""
    isolated_home.mkdir(parents=True, exist_ok=True)
    file = isolated_home / "settings.json"
    file.write_text('{"theme": "dark", "accent": "sky"}', encoding="utf-8")
    assert Settings().get("accent") == "theme"
    file.write_text('{"theme": "dark", "accent": "pink"}', encoding="utf-8")
    assert Settings().get("accent") == "pink"
    file.write_text('{"palette": "default", "accent": "sky"}', encoding="utf-8")
    assert Settings().get("accent") == "sky"


def test_recents_most_recent_first_and_capped(isolated_home):
    s = Settings()
    for i in range(RECENT_MAX + 3):
        s.touch_recent(f"t{i}")
    s.touch_recent("t5")
    recents = s.get("recents")
    assert recents[0] == "t5"
    assert len(recents) == RECENT_MAX
    assert len(set(recents)) == RECENT_MAX


def test_pet_count_is_a_plain_number(isolated_home):
    """캐릭터를 누른 횟수: 0 이상의 정수만(참·거짓, 음수, 글자는 안 받음)."""
    s = Settings()
    assert s.get("pet_count") == 0
    s.update({"pet_count": 12})
    assert Settings().get("pet_count") == 12
    for bad in (True, -1, "3", 1.5):
        with pytest.raises(ValueError):
            s.update({"pet_count": bad})
