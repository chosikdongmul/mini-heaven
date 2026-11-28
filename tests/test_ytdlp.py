"""다운로드 도우미: 형식 고르기, 진행률 읽기, 오류 분류, 실패 시 업데이트 제안."""

from __future__ import annotations

import json

import pytest

from app.api import Api
from app.core import engines, ytdlp
from app.core.registry import Registry


def test_first_url():
    assert ytdlp.first_url("이거 봐 https://youtu.be/abc?si=1, 재밌어") == "https://youtu.be/abc?si=1"
    assert ytdlp.first_url("링크 없음") is None
    assert ytdlp.first_url(None) is None
    assert ytdlp.first_url("x" * 5000 + " https://a.b") is None


def test_format_args():
    mp4 = ytdlp.format_args({"format": "mp4", "quality": "1080"})
    assert mp4[mp4.index("-S") + 1] == "res:1080,vcodec:h264,acodec:m4a"
    assert "--merge-output-format" in mp4
    best = ytdlp.format_args({"format": "mp4", "quality": "best"})
    assert best[best.index("-S") + 1].startswith("res,")
    mp3 = ytdlp.format_args({"format": "mp3", "audio_quality": "320"})
    assert mp3[-4:] == ["--audio-format", "mp3", "--audio-quality", "320K"]
    assert ytdlp.format_args({"format": "m4a"})[1] == "ba[ext=m4a]/ba/b"


def test_download_args():
    args = ytdlp.download_args("https://x/y", {"format": "mp4", "subtitles": True, "thumbnail": True}, "C:/out", ["--x"])
    assert args[-3:] == ["--x", "--", "https://x/y"]  # 링크는 항상 맨 끝, -- 뒤
    assert "--no-playlist" in args and "--ignore-config" in args
    assert "--write-subs" in args and "--write-thumbnail" in args
    playlist = ytdlp.download_args("https://x/y", {"playlist": True}, "C:/out")
    assert "--yes-playlist" in playlist
    assert playlist[playlist.index("-o") + 1].startswith("%(playlist_index)")  # 폴더 없이 파일로
    assert "/" not in playlist[playlist.index("-o") + 1]


def test_parse_progress():
    assert ytdlp.parse_progress("MHPROG|500|1000|NA|2|5") == (0.5, 2, 5)
    assert ytdlp.parse_progress("MHPROG|500|NA|2000|NA|NA") == (0.25, None, None)
    assert ytdlp.parse_progress("[download] 50%") == (None, None, None)


@pytest.mark.parametrize("text,code,updatable", [
    ("ERROR: [youtube] x: Video unavailable", "dl_unavailable", False),
    ("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "dl_unavailable", False),
    ("ERROR: [youtube] x: Sign in to confirm your age.", "dl_age", False),
    ("ERROR: [youtube] x: Sign in to confirm you're not a bot", "dl_blocked", True),
    ("ERROR: Unsupported URL: https://example.com", "dl_unsupported", False),
    ("ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>", "dl_network", False),
    ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "dl_failed", True),
    ("ERROR: Requested format is not available", "dl_failed", True),
])
def test_classify(text, code, updatable):
    assert ytdlp.classify(text) == (code, updatable)


def test_failed_download_offers_update(monkeypatch, tmp_path):
    """yt-dlp가 403으로 실패하면 update_retry가 붙고, 임시 폴더는 남지 않는다."""
    monkeypatch.setattr(engines, "find", lambda e: tmp_path / f"{e}.exe")

    def fake_run(engine_id, args, *, cancel, on_line=None, cwd=None, env=None):
        for line in ("[youtube] x: Downloading webpage", "ERROR: unable to download video data: HTTP Error 403: Forbidden"):
            on_line(line)
        return 1

    monkeypatch.setattr(engines, "run", fake_run)
    api = Api()
    out = tmp_path / "out"
    api.set_settings({"output_mode": "folder", "output_folder": str(out)})
    [job] = api.run_tool("media_download", [], {"url": "https://www.youtube.com/watch?v=abc"})
    assert api._queue.wait_all(10)
    job = api._queue.get(job["id"])
    assert job.state == "failed"
    assert job.error["code"] == "dl_failed" and job.error["params"]["update_retry"] is True
    assert "403" in job.error["detail"]
    assert list(out.iterdir()) == []


def test_no_url(tmp_path):
    api = Api()
    [job] = api.run_tool("media_download", [], {"url": "  "})
    assert api._queue.wait_all(10)
    assert api._queue.get(job["id"]).error["code"] == "no_url"
    assert api.download_info("링크 아님") == {"error": "no_url", "update_retry": False}


def test_manifest_is_link_tool():
    m = Registry().get("media_download").manifest
    assert m["link"] is True and m["inputs"] == [] and m["category"] == "download"
    assert json.dumps(m, ensure_ascii=False).count("재생목록") >= 1
