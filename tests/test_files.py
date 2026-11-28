from pathlib import Path

from app.core import files


def test_output_name_keeps_korean_spaces_emoji():
    assert files.output_name(r"C:\x\가족 여행 🎉.mp4", "자르기") == "가족 여행 🎉_자르기.mp4"
    assert files.output_name("a/b/노래.wav", "변환", "mp3") == "노래_변환.mp3"
    assert files.output_name("a/b/노래.wav", "변환", ".mp3") == "노래_변환.mp3"


def test_output_name_replaces_only_invalid_chars():
    assert files.output_name("x/파일.txt", 'a:b?') == "파일_a_b_.txt"


def test_unique_path_numbers(tmp_path):
    target = tmp_path / "사진_변환.jpg"
    assert files.unique_path(target) == target
    target.write_bytes(b"")
    assert files.unique_path(target) == tmp_path / "사진_변환 (2).jpg"
    (tmp_path / "사진_변환 (2).jpg").write_bytes(b"")
    assert files.unique_path(target) == tmp_path / "사진_변환 (3).jpg"


def test_partial_path_keeps_extension(tmp_path):
    p = files.partial_path(tmp_path / "영상_자르기.mp4")
    assert p.suffix == ".mp4"
    assert files.PARTIAL_MARK in p.name


def test_mime_and_matching(tmp_path):
    assert files.mime_of("a.MP4") == "video/mp4"
    assert files.mime_of("a.heic") == "image/heic"
    assert files.mime_of("문서.hwp") == "application/x-hwp"
    assert files.matches("a.mov", ["video/*", "audio/*"])
    assert files.matches("a.wav", ["video/*", "audio/*"])
    assert not files.matches("a.pdf", ["video/*"])
    assert files.matches("보고서.HWP", [".hwp"])
    assert files.matches("아무거나.xyz", ["*/*"])
    assert not files.matches(tmp_path, ["*/*"])  # 폴더는 */* 에 안 맞음
    assert files.matches(tmp_path, ["inode/directory"])


def test_is_writable_dir(tmp_path):
    assert files.is_writable_dir(tmp_path / "새 폴더")
    assert (tmp_path / "새 폴더").is_dir()
    assert list((tmp_path / "새 폴더").iterdir()) == []
