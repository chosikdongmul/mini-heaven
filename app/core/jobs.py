"""작업 큐. 동시에 MAX_RUNNING개까지 실행하고 나머지는 줄을 선다.

도구는 run(ctx, inputs, options) 하나만 구현한다. 결과 파일은 ctx.new_output()이 주는 임시 경로에
쓰고, 작업이 성공해야 최종 이름으로 바뀐다. 실패·취소되면 임시 파일은 지워진다. 원본은 건드리지 않는다.
"""

from __future__ import annotations

import itertools
import os
import shutil
import threading
import time
import traceback
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import engines, files, paths
from .events import EventBus
from .registry import Registry

MAX_RUNNING = 2
PROGRESS_INTERVAL = 0.2  # 진행률 알림은 1초에 5번까지
HISTORY_MAX = 100

QUEUED, RUNNING, DONE, FAILED, CANCELED = "queued", "running", "done", "failed", "canceled"
FINISHED = (DONE, FAILED, CANCELED)


class ToolError(Exception):
    """사용자에게 보여 줄 실패. code는 ko.json의 error.<code> 문구로 바뀐다."""

    def __init__(self, code: str, detail: str = "", **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.params = params



def _working_dir() -> Path | None:
    """작업 중 임시 폴더를 두는 곳(%APPDATA%/MiniHeaven/working). 하루 지난 찌꺼기(강제 종료 등)는 치운다."""
    try:
        work = paths.data_dir() / "working"
        work.mkdir(parents=True, exist_ok=True)
        for old in work.iterdir():
            if time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
        return work
    except OSError:
        return None


def _log_failure(job) -> None:
    """실패한 작업을 앱 기록(설치본은 logs\\app.log)에 남긴다: 언제·어느 도구·무슨 오류·자세한 내용"""
    import sys

    err = job.error or {}
    detail = str(err.get("detail") or "").strip().replace("\n", "\n    ")
    try:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] 작업 실패 {job.tool_id} ({job.id}): {err.get('code')} {err.get('params') or ''}"
              + (f"\n    {detail[:4000]}" if detail else ""), file=sys.stderr, flush=True)
    except Exception:  # 기록을 못 남겨도 작업 처리는 계속
        pass

@dataclass
class _Output:
    final: Path       # 원하는 최종 경로(번호는 확정할 때 붙임)
    partial: Path     # 실제로 쓰는 임시 경로


class JobContext:
    def __init__(self, job: "Job", queue: "JobQueue") -> None:
        self._job = job
        self._queue = queue
        self.cancel_event = threading.Event()
        self._outputs: list[_Output] = []
        self._dirs: list[tuple[Path, Path]] = []  # (임시 폴더, 최종 폴더)
        self._results: list[str] = []  # 새로 만들지 않은 결과(이름만 바꾼 파일 등)

    @property
    def job_id(self) -> str:
        return self._job.id

    # --- 진행 상황 ---
    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise engines.Cancelled()

    def progress(self, fraction: float, message: str | None = None, **params: Any) -> None:
        """fraction은 0~1. message는 ko.json의 message.<code>."""
        self.check_cancel()
        self._queue._report(self._job, max(0.0, min(1.0, fraction)), message, params)

    def sleep(self, seconds: float) -> None:
        """취소되면 바로 깨어나는 sleep."""
        if self.cancel_event.wait(seconds):
            raise engines.Cancelled()

    # --- 결과 파일 ---
    def new_output(self, source: str | os.PathLike, ext: str | None = None, task: str | None = None) -> Path:
        """결과를 쓸 임시 경로를 준다. 이름은 `원본이름_작업명.확장자`로 확정된다."""
        folder = self._queue.output_dir_for(Path(source))
        folder.mkdir(parents=True, exist_ok=True)
        name = files.output_name(source, task or self._job.output_task, ext)
        final = folder / name
        out = _Output(final=final, partial=files.partial_path(final))
        self._outputs.append(out)
        return out.partial

    def new_output_dir(self, folder: Path | None = None, kind: str = "downloads") -> Path:
        """엔진이 파일 이름을 직접 정하는 작업(다운로드)용 임시 폴더. 성공하면 안의 것을 최종 폴더로 옮긴다.

        folder를 안 주면 설정의 저장 위치(정해 둔 폴더, 없으면 '다운로드' 폴더).
        받는 동안 저장 폴더에 낯선 임시 폴더가 보이지 않게, 같은 드라이브면 앱 데이터 폴더 안에서 받는다
        (다 받으면 이름만 바꿔 옮기므로 빠름). 드라이브가 다르면 저장 폴더 안에 숨김 폴더로 둔다."""
        target = folder or self._queue.output_dir_for(None, kind)
        target.mkdir(parents=True, exist_ok=True)
        name = f"{files.PARTIAL_MARK}-{uuid.uuid4().hex[:8]}"
        work = _working_dir()
        if work is not None and work.drive.lower() == target.resolve().drive.lower():
            temp = work / name
            temp.mkdir()
        else:
            temp = target / name
            temp.mkdir()
            files.hide(temp)
        self._dirs.append((temp, target))
        return temp

    def note(self, code: str, **params: Any) -> None:
        """끝난 뒤 결과 아래에 보여 줄 안내(ko.json 의 note.<code>)."""
        self._job.note = {"code": code, "params": params}

    def status(self, fraction: float, message: str, **params: Any) -> None:
        """progress 와 같지만 취소를 확인하지 않는다(녹음처럼 취소돼도 마무리를 스스로 하는 곳)."""
        self._queue._report(self._job, max(0.0, min(1.0, fraction)), message, params)

    def output_folder(self, kind: str = "downloads") -> Path:
        """원본 없이 새로 만드는 파일(녹음 등)을 둘 폴더(설정의 저장 위치를 따름)."""
        return self._queue.output_dir_for(None, kind)

    def set_inputs(self, items: list[str]) -> None:
        """넣은 파일 없이 시작한 작업이 스스로 만든 원본(예: 마이크 녹음)을 작업 이름으로 보이게."""
        self._job.inputs = list(items)
        self._queue._emit(self._job)

    def add_result(self, items: list[str]) -> None:
        """새 파일이 아닌 결과(예: 이름을 바꾼 파일)를 결과 목록에 넣는다."""
        self._results.extend(items)

    def run_engine(self, engine_id: str, args: list[str], on_line: Callable[[str], None] | None = None,
                   env: dict[str, str] | None = None) -> int:
        return engines.run(engine_id, args, cancel=self.cancel_event, on_line=on_line, env=env)

    def _commit(self) -> list[str]:
        done = list(self._results)
        for temp, target in self._dirs:
            for child in sorted(temp.iterdir()):
                dest = files.unique_path(target / child.name)
                os.replace(child, dest)
                done += [str(f) for f in sorted(dest.rglob("*")) if f.is_file()] if dest.is_dir() else [str(dest)]
            shutil.rmtree(temp, ignore_errors=True)
        for out in self._outputs:
            if not out.partial.exists():
                continue
            target = files.unique_path(out.final)
            os.replace(out.partial, target)
            done.append(str(target))
        return done

    def _discard(self) -> None:
        for temp, _ in self._dirs:
            # 막 끝난 엔진이 파일을 늦게 놓아줄 수 있어 몇 번 다시 해 본다
            for _ in range(20):
                shutil.rmtree(temp, ignore_errors=True)
                if not temp.exists():
                    break
                time.sleep(0.1)
        for out in self._outputs:
            try:
                out.partial.unlink(missing_ok=True)
            except OSError:
                pass


_ids = itertools.count(1)


@dataclass
class Job:
    tool_id: str
    tool_name: str
    output_task: str
    inputs: list[str]
    options: dict[str, Any]
    batch: str = ""
    id: str = field(default_factory=lambda: f"j{next(_ids)}")
    state: str = QUEUED
    progress: float = 0.0
    eta: float | None = None
    message: dict[str, Any] | None = None
    outputs: list[str] = field(default_factory=list)
    error: dict[str, Any] | None = None
    note: dict[str, Any] | None = None
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    ctx: JobContext | None = field(default=None, repr=False)
    _last_emit: float = field(default=0.0, repr=False)
    _last_code: str | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "tool_id": self.tool_id, "tool_name": self.tool_name,
            "inputs": self.inputs, "options": self.options, "batch": self.batch,
            "state": self.state, "progress": round(self.progress, 4), "eta": self.eta,
            "message": self.message, "outputs": self.outputs, "error": self.error, "note": self.note,
            "created": self.created, "started": self.started, "finished": self.finished,
        }


class JobQueue:
    def __init__(self, registry: Registry, events: EventBus, output_dir: Callable[..., Path]) -> None:
        self.registry = registry
        self.events = events
        self._output_dir = output_dir
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._waiting: deque[Job] = deque()
        self._running = 0
        self._commit_lock = threading.Lock()  # 두 작업이 같은 이름을 동시에 고르지 않게

    def output_dir_for(self, source: Path | None, kind: str = "downloads") -> Path:
        return self._output_dir(source, kind) if source is None else self._output_dir(source)

    # --- 바깥에서 부르는 것 ---
    def submit(self, tool_id: str, inputs: list[str], options: dict[str, Any]) -> list[Job]:
        tool = self.registry.get(tool_id)
        m = tool.manifest
        groups = [inputs] if m["batch"] == "all" or not inputs else [[p] for p in inputs]
        batch = f"b{next(_ids)}"
        created = []
        with self._lock:
            for group in groups:
                job = Job(m["id"], m["name"], m["output_task"], list(group), dict(options), batch)
                self._jobs[job.id] = job
                self._waiting.append(job)
                created.append(job)
            self._trim_history()
        for job in created:
            self._emit(job)
        self._pump()
        return created

    def cancel(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.state in FINISHED:
                return
            if job.state == QUEUED:
                self._waiting.remove(job)
                job.state = CANCELED
                job.finished = time.time()
            elif job.ctx is not None:
                job.ctx.cancel_event.set()
                return  # 실행 중인 작업은 스레드가 정리하고 알린다
        self._emit(job)

    def clear_finished(self) -> None:
        with self._lock:
            for jid in [j.id for j in self._jobs.values() if j.state in FINISHED]:
                del self._jobs[jid]
        self.events.emit("jobs", self.list())

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [j.to_dict() for j in self._jobs.values()]

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def wait_all(self, timeout: float = 30) -> bool:
        """테스트용: 모든 작업이 끝날 때까지 기다린다."""
        end = time.time() + timeout
        while time.time() < end:
            with self._lock:
                if all(j.state in FINISHED for j in self._jobs.values()):
                    return True
            time.sleep(0.02)
        return False

    @property
    def running_count(self) -> int:
        return self._running

    # --- 안쪽 ---
    def _trim_history(self) -> None:
        finished = [j for j in self._jobs.values() if j.state in FINISHED]
        for job in finished[: max(0, len(finished) - HISTORY_MAX)]:
            del self._jobs[job.id]

    def _pump(self) -> None:
        with self._lock:
            while self._running < MAX_RUNNING and self._waiting:
                job = self._waiting.popleft()
                job.state = RUNNING
                job.started = time.time()
                job.ctx = JobContext(job, self)
                self._running += 1
                threading.Thread(target=self._work, args=(job,), daemon=True, name=job.id).start()

    def _work(self, job: Job) -> None:
        self._emit(job)
        ctx = job.ctx
        assert ctx is not None
        try:
            module = self.registry.get(job.tool_id).load()
            module.run(ctx, job.inputs, job.options)
            ctx.check_cancel()
            with self._commit_lock:
                job.outputs = ctx._commit()
            job.state = DONE
            job.progress = 1.0
        except engines.Cancelled:
            ctx._discard()
            job.state = CANCELED
        except ToolError as exc:
            ctx._discard()
            job.state = FAILED
            job.error = {"code": exc.code, "detail": exc.detail, "params": exc.params}
            _log_failure(job)
        except engines.EngineMissing as exc:
            ctx._discard()
            job.state = FAILED
            job.error = {"code": "engine_missing", "detail": "", "params": {"engine": exc.engine_id}}
        except Exception as exc:  # 도구 버그도 앱을 멈추지 않게
            ctx._discard()
            job.state = FAILED
            job.error = {
                "code": "unexpected",
                "detail": "".join(traceback.format_exception_only(exc)).strip(),
                "params": {},
            }
            _log_failure(job)
            traceback.print_exc()
        finally:
            job.finished = time.time()
            job.eta = None
            job.message = None
            with self._lock:
                self._running -= 1
            self._emit(job)
            self._pump()

    def _report(self, job: Job, fraction: float, message: str | None, params: dict[str, Any]) -> None:
        job.progress = fraction
        if message:
            job.message = {"code": message, "params": params}
        if job.started and 0.02 < fraction < 1:
            elapsed = time.time() - job.started
            job.eta = round(elapsed * (1 - fraction) / fraction, 1)
        now = time.monotonic()
        # 단계가 바뀌면(예: 녹화 → '확인해 주세요') 간격과 상관없이 바로 알린다: 그 뒤로 한동안 소식이 없을 수 있다
        if now - job._last_emit >= PROGRESS_INTERVAL or (message and message != job._last_code):
            job._last_emit = now
            job._last_code = message or job._last_code
            self._emit(job)

    def _emit(self, job: Job) -> None:
        self.events.emit("job", job.to_dict())
