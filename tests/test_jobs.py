"""작업 큐: 동시 2개, 줄 서기, 진행률, 취소 시 반쯤 만든 파일 정리, 원본 보존."""

import threading
import time
from pathlib import Path

from app.core import jobs as jobs_mod
from app.core.events import EventBus
from app.core.jobs import JobQueue
from app.core.registry import Registry

from conftest import make_file
from test_registry import manifest, write_tool

SLOW_TOOL = """
import time
def run(ctx, inputs, options):
    out = ctx.new_output(inputs[0], ext=".txt")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("partial")
        for i in range(int(options.get("steps", 10))):
            ctx.sleep(0.05)
            ctx.progress((i + 1) / int(options.get("steps", 10)))
"""

CRASH_TOOL = """
def run(ctx, inputs, options):
    ctx.new_output(inputs[0]).write_text("half")
    raise RuntimeError("boom")
"""


def queue_with(tmp_path, tools: dict[str, str]):
    folder = tmp_path / "tools"
    for tool_id, code in tools.items():
        write_tool(folder, manifest(tool_id, inputs=["*/*"], output_task="처리"), code)
    events = EventBus()
    seen = []
    events.subscribe(lambda kind, payload: seen.append((kind, payload)))
    q = JobQueue(Registry(folder), events, lambda src: src.parent)
    return q, seen


def test_runs_at_most_two_at_once(tmp_path, workdir):
    q, _ = queue_with(tmp_path, {"slow": SLOW_TOOL})
    files = [str(make_file(workdir, f"파일 {i}.bin")) for i in range(5)]
    peak = 0
    stop = threading.Event()

    def watch():
        nonlocal peak
        while not stop.is_set():
            peak = max(peak, q.running_count)
            time.sleep(0.005)

    threading.Thread(target=watch, daemon=True).start()
    created = q.submit("slow", files, {"steps": 4})
    assert len(created) == 5 and len({j.batch for j in created}) == 1
    assert q.wait_all(20)
    stop.set()
    assert peak == jobs_mod.MAX_RUNNING
    assert all(j["state"] == "done" for j in q.list())


def test_output_naming_and_original_untouched(tmp_path, workdir):
    q, _ = queue_with(tmp_path, {"slow": SLOW_TOOL})
    src = make_file(workdir, "가족 여행 🎉.mp4", b"original bytes")
    before = (src.read_bytes(), src.stat().st_mtime)
    q.submit("slow", [str(src)], {"steps": 2})
    q.submit("slow", [str(src)], {"steps": 2})
    assert q.wait_all(10)
    outputs = sorted(o for j in q.list() for o in j["outputs"])
    assert [Path(o).name for o in outputs] == ["가족 여행 🎉_처리 (2).txt", "가족 여행 🎉_처리.txt"]
    assert (src.read_bytes(), src.stat().st_mtime) == before
    # 임시 파일이 남지 않음
    assert not [p for p in workdir.iterdir() if ".mh-partial" in p.name]


def test_progress_events_and_eta(tmp_path, workdir):
    q, seen = queue_with(tmp_path, {"slow": SLOW_TOOL})
    q.submit("slow", [str(make_file(workdir, "a.bin"))], {"steps": 20})
    assert q.wait_all(10)
    states = [p["state"] for k, p in seen if k == "job"]
    assert states[0] == "queued" and states[-1] == "done" and "running" in states
    progresses = [p["progress"] for k, p in seen if k == "job" and p["state"] == "running"]
    assert any(0 < x < 1 for x in progresses)
    assert any(p["eta"] is not None for k, p in seen if k == "job" and p["state"] == "running")


def test_cancel_running_removes_partial_file(tmp_path, workdir):
    q, _ = queue_with(tmp_path, {"slow": SLOW_TOOL})
    src = make_file(workdir, "긴 작업.bin")
    [job] = q.submit("slow", [str(src)], {"steps": 200})
    deadline = time.time() + 5
    while job.progress < 0.05 and time.time() < deadline:
        time.sleep(0.01)
    assert [p for p in workdir.iterdir() if ".mh-partial" in p.name]  # 쓰는 중
    q.cancel(job.id)
    assert q.wait_all(5)
    assert job.state == "canceled"
    assert sorted(p.name for p in workdir.iterdir()) == ["긴 작업.bin"]


def test_cancel_queued_job(tmp_path, workdir):
    q, _ = queue_with(tmp_path, {"slow": SLOW_TOOL})
    jobs = q.submit("slow", [str(make_file(workdir, f"{i}.bin")) for i in range(3)], {"steps": 100})
    q.cancel(jobs[2].id)  # 세 번째는 아직 줄 서는 중
    assert jobs[2].state == "canceled"
    for j in jobs[:2]:
        q.cancel(j.id)
    assert q.wait_all(5)


def test_crash_becomes_failed_and_cleans_up(tmp_path, workdir):
    q, _ = queue_with(tmp_path, {"crash": CRASH_TOOL})
    src = make_file(workdir, "x.bin")
    [job] = q.submit("crash", [str(src)], {})
    assert q.wait_all(5)
    assert job.state == "failed"
    assert job.error["code"] == "unexpected" and "boom" in job.error["detail"]
    assert sorted(p.name for p in workdir.iterdir()) == ["x.bin"]


def test_clear_finished(tmp_path, workdir):
    q, seen = queue_with(tmp_path, {"slow": SLOW_TOOL})
    q.submit("slow", [str(make_file(workdir, "a.bin"))], {"steps": 1})
    assert q.wait_all(5)
    q.clear_finished()
    assert q.list() == []
    assert seen[-1] == ("jobs", [])
