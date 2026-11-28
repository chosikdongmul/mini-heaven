"""엔진 업데이트: 체크섬 읽기, 버전 비교, 파일 바꾸기(실패하면 그대로)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.core import engines, updater


def test_expected_hash_both_formats():
    h = "ab" * 32
    assert updater.expected_hash(f"{h}  yt-dlp.exe\n{'cd' * 32}  other\n", "yt-dlp.exe") == h
    assert updater.expected_hash(f"{h} *yt-dlp.exe", "yt-dlp.exe") == h
    ps = f"\r\nAlgorithm : SHA256\r\nHash      : {h.upper()}\r\nPath      : C:\\a\\deno\\target\\release\\deno.zip\r\n"
    assert updater.expected_hash(ps, "deno.zip") == h
    assert updater.expected_hash(ps, "other.zip") is None


def test_is_newer():
    assert updater.is_newer("2026.11.23", "2026.11.9")
    assert not updater.is_newer("2026.11.23", "2026.11.23")
    assert updater.is_newer("2.9.8", None)
    assert not updater.is_newer("2.9.8", "2.10.0")


@pytest.fixture
def fake_engines(tmp_path, monkeypatch):
    folder = tmp_path / "engines"
    (folder / "yt-dlp").mkdir(parents=True)
    (folder / "yt-dlp" / "yt-dlp.exe").write_bytes(b"old")
    monkeypatch.setenv("MINIHEAVEN_ENGINES", str(folder))
    versions = {"yt-dlp": "2026.01.01", "deno": "9.9.9"}
    monkeypatch.setattr(engines, "version", lambda engine_id: versions.get(engine_id))
    return folder, versions


def fake_release(tmp_path: Path, content: bytes, good_hash: bool = True) -> dict:
    new = tmp_path / "new-yt-dlp.exe"
    new.write_bytes(content)
    digest = hashlib.sha256(content if good_hash else b"tampered").hexdigest()
    sums = tmp_path / "SHA2-256SUMS"
    sums.write_text(f"{digest}  yt-dlp.exe\n", encoding="utf-8")
    return {"version": "2099.01.01", "url": new.as_uri(), "sums": sums.as_uri(), "name": "yt-dlp.exe"}


def test_update_replaces_ytdlp(tmp_path, fake_engines, monkeypatch):
    folder, versions = fake_engines
    release = fake_release(tmp_path, b"new build")
    monkeypatch.setitem(updater.UPDATABLE, "yt-dlp", (lambda: release, updater.install_ytdlp))
    monkeypatch.setitem(updater.UPDATABLE, "deno", (lambda: {"version": "1.0.0"}, None))  # 이미 최신

    def after_install(*a):
        updater.install_ytdlp(*a)
        versions["yt-dlp"] = "2099.01.01"

    monkeypatch.setitem(updater.UPDATABLE, "yt-dlp", (lambda: release, after_install))
    seen = []
    result = updater.update_engines(lambda e, got, total: seen.append(e))
    assert result["ok"], result
    assert result["updated"] == [{"id": "yt-dlp", "from": "2026.01.01", "to": "2099.01.01"}]
    assert result["current"] == [{"id": "deno", "version": "9.9.9"}]
    assert (folder / "yt-dlp" / "yt-dlp.exe").read_bytes() == b"new build"
    assert seen and set(seen) == {"yt-dlp"}
    assert not list((folder / "yt-dlp").glob("*.new"))


def test_bad_checksum_keeps_old_file(tmp_path, fake_engines, monkeypatch):
    folder, _ = fake_engines
    release = fake_release(tmp_path, b"evil", good_hash=False)
    monkeypatch.setitem(updater.UPDATABLE, "yt-dlp", (lambda: release, updater.install_ytdlp))
    result = updater.update_engines()
    assert not result["ok"] and result["code"] == "bad_checksum"
    assert (folder / "yt-dlp" / "yt-dlp.exe").read_bytes() == b"old"


def test_network_error_is_reported(monkeypatch, fake_engines):
    def boom():
        raise updater.UpdateError("network", "offline")

    monkeypatch.setitem(updater.UPDATABLE, "yt-dlp", (boom, None))
    assert updater.update_engines()["code"] == "network"
