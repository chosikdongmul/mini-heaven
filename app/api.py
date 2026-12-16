"""화면(JS)에서 부르는 함수들. window.pywebview.api.<이름>(...)으로 불린다.

pywebview는 이 객체의 공개 속성을 모두 화면에 노출하므로, 내부 객체는 밑줄로 시작하는 이름에 둔다.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
from pathlib import Path
from typing import Any

import threading

from .core import assets, clipboard, files, hwp, images, media, organize, paths, pdf, rename, speech, updater, ytdlp
from .core.events import EventBus
from .core import engines
from .core.jobs import JobQueue, ToolError
from .core.mediaserver import MediaServer
from .core.registry import CATEGORIES, Registry, normalize_options
from .core.settings import Settings


def system_prefers_dark() -> bool:
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return value == 0
    except OSError:
        return False


class Api:
    def __init__(self, settings: Settings | None = None, registry: Registry | None = None) -> None:
        self._settings = settings or Settings()
        self._registry = registry or Registry()
        self._events = EventBus()
        self._queue = JobQueue(self._registry, self._events, self._output_dir)
        self._window = None
        self._media = MediaServer()
        self._hotkey = None
        self._pending_open: list[str] = []  # 탐색기 메뉴로 처음 켤 때 넘어온 파일
        self._recbar = None
        self._rec_hotkey = None
        self._recframe = None
        from .core import recorder

        recorder.hooks.update(begin=self._record_begin, end=self._record_end, bar=self._record_bar)

    # --- 창 연결 (main.py) ---
    def _attach(self, window) -> None:
        self._window = window
        self._events.attach_window(window)
        self._apply_hotkey()

    def _apply_hotkey(self) -> None:
        """설정의 '캡처 단축키'를 켜고 끈다(창이 있을 때만)."""
        if self._window is None:
            return
        from .core import capture

        on = self._settings.get("capture_hotkey")
        if on and self._hotkey is None:
            self._hotkey = capture.Hotkey(self._hotkey_capture)
            if not self._hotkey.start():
                self._hotkey = None
                self._events.emit("hotkey", {"ok": False})
        elif not on and self._hotkey is not None:
            self._hotkey.stop()
            self._hotkey = None

    def _output_dir(self, source: Path | None, kind: str = "downloads") -> Path:
        """원본이 있으면 원본 옆, 다운로드처럼 원본이 없으면 '다운로드' 폴더. 설정에서 정해 둔 폴더가 먼저."""
        s = self._settings.all()
        if source is None and kind == "downloads" and s["download_folder"]:  # 다운로드 화면에서 고른 폴더가 먼저
            folder = Path(s["download_folder"])
            if files.is_writable_dir(folder):
                return folder
        if s["output_mode"] == "folder" and s["output_folder"]:
            folder = Path(s["output_folder"])
            if files.is_writable_dir(folder):
                return folder
        if source is None and kind in ("pictures", "videos", "documents"):
            # 화면 캡처 → 사진\미니프로그램천국, 화면 녹화 → 동영상\미니프로그램천국, 마이크 녹음 → 문서\미니프로그램천국
            base = {"pictures": paths.pictures_dir, "videos": paths.videos_dir, "documents": paths.documents_dir}[kind]()
            target = base / paths.APP_NAME
            return target if files.is_writable_dir(target) else paths.fallback_output_dir()
        if source is None:
            downloads = paths.downloads_dir()
            return downloads if files.is_writable_dir(downloads) else paths.fallback_output_dir()
        if source.parent.resolve() == clipboard.folder().resolve():  # 클립보드 그림은 앱 데이터 폴더에 있으니 결과는 '사진\미니프로그램천국'
            target = paths.pictures_dir() / paths.APP_NAME
            return target if files.is_writable_dir(target) else paths.fallback_output_dir()
        if files.is_writable_dir(source.parent):
            return source.parent
        return paths.fallback_output_dir()

    def open_maker_page(self) -> bool:
        """만든 사람의 깃허브 페이지를 기본 브라우저로(정해 둔 주소만 연다)"""
        import webbrowser

        return webbrowser.open(paths.MAKER_URL)

    # --- 사용 설명서 (guide/guide.md, 열 때마다 새로 읽음) ---
    def guide(self) -> dict | None:
        from .core import guide

        return guide.load(self._registry.manifests())

    def guide_image(self, name: str) -> str | None:
        from .core import guide

        return guide.image(str(name))

    def guide_document(self) -> str | None:
        """같은 글을 그림까지 담은 HTML 문서로 만들어 기본 브라우저로 연다(남에게 보내도 되는 한 파일)."""
        from .core import guide

        target = guide.write_html(paths.data_dir() / guide.DOC_NAME, self._registry.manifests())
        if target is None:
            return None
        os.startfile(target)  # noqa: S606 — 앱이 방금 만든 설명서 문서
        return str(target)

    # --- 처음 한 번 ---
    def bootstrap(self) -> dict[str, Any]:
        return {
            "app": {"name": paths.APP_NAME, "version": paths.VERSION,
                    "maker": {"name": paths.MAKER, "mark": assets.maker_mark()}},
            "categories": CATEGORIES,
            "tools": self._registry.manifests(),
            "tool_errors": self._registry.errors,
            "settings": self._settings.all(),
            "themes": assets.themes(),
            "characters": assets.characters(),
            "jobs": self._queue.list(),
            "system": {"dark": system_prefers_dark()},
            "open": [p for p in self._take_pending() if Path(p).exists()],
        }

    def _take_pending(self) -> list[str]:
        items, self._pending_open = self._pending_open, []
        return items

    def system_theme(self) -> dict[str, bool]:
        return {"dark": system_prefers_dark()}

    def set_titlebar(self, colors: dict[str, Any]) -> bool:
        """창 맨 위 제목 줄을 지금 테마 색으로(화면이 테마를 바꿀 때마다 부름). 윈도우 11 에서만 색이 바뀐다."""
        from .core import titlebar

        if self._window is None:
            return False
        try:
            hwnds = titlebar.own_windows(self._window.title)
            return any([titlebar.apply(h, caption=str(colors["caption"]), text=str(colors["text"]),
                                       border=str(colors["border"]), dark=bool(colors["dark"])) for h in hwnds])
        except (KeyError, ValueError, OSError):
            return False

    # --- 설정 ---
    def set_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        result = self._settings.update(patch)
        if "capture_hotkey" in patch:
            self._apply_hotkey()
        self._events.emit("settings", result)
        return result

    def toggle_favorite(self, tool_id: str) -> dict[str, Any]:
        favorites = self._settings.get("favorites")
        if tool_id in favorites:
            favorites.remove(tool_id)
        elif tool_id in self._registry.tools:
            favorites.append(tool_id)
        return self.set_settings({"favorites": favorites})

    def mark_notice(self, notice_id: str) -> dict[str, Any]:
        seen = self._settings.get("notices_seen")
        if notice_id not in seen:
            seen.append(notice_id)
        return self.set_settings({"notices_seen": seen})

    # --- 파일 ---
    def describe_files(self, items: list[str]) -> list[dict[str, Any]]:
        result = []
        for item in items:
            p = Path(item)
            if not p.exists():
                continue
            result.append({
                "path": str(p),
                "name": p.name,
                "size": p.stat().st_size if p.is_file() else None,
                "mime": files.mime_of(p),
                "is_dir": p.is_dir(),
            })
        return result

    def recommend(self, items: list[str]) -> list[str]:
        existing = [p for p in items if Path(p).exists()]
        return self._registry.recommend(existing)

    def filter_inputs(self, tool_id: str, items: list[str]) -> list[str]:
        """이 도구가 받을 수 있는 파일만 남긴다."""
        patterns = self._registry.get(tool_id).manifest["inputs"]
        return [p for p in items if Path(p).exists() and files.matches(p, patterns)]

    def pick_files(self, tool_id: str | None = None) -> list[str]:
        if self._window is None:
            return []
        import webview

        multi = True
        file_types: tuple[str, ...] = ()
        if tool_id and tool_id in self._registry.tools:
            m = self._registry.get(tool_id).manifest
            if m["inputs"] == ["inode/directory"]:  # 폴더만 받는 도구
                folder = self.pick_folder()
                return [folder] if folder else []
            multi = bool(m["multi"])
            exts = [p for p in m["inputs"] if p.startswith(".")]
            if exts:
                pattern = ";".join(f"*{e}" for e in exts)
                file_types = (f"지원하는 파일 ({pattern})", "모든 파일 (*.*)")
        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=multi, file_types=file_types
        )
        return list(chosen or [])

    def pick_folder(self) -> str | None:
        if self._window is None:
            return None
        import webview

        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None

    def download_folder(self) -> str:
        """다운로드를 저장할 실제 폴더(고른 폴더 → 설정의 저장 폴더 → 다운로드 폴더)."""
        return str(self._output_dir(None, "downloads"))

    def open_folder(self, target: str) -> bool:
        p = Path(target)
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
            return True
        if p.is_dir():
            os.startfile(p)  # noqa: S606 — 사용자가 고른 폴더를 탐색기로 연다
            return True
        return False

    def open_file(self, target: str) -> bool:
        p = Path(target)
        if p.is_file():
            os.startfile(p)  # noqa: S606
            return True
        return False

    # --- 미리보기 (자르기·볼륨 화면) ---
    def _media_file(self, target: str) -> Path | None:
        p = Path(target)
        return p if p.is_file() and files.matches(p, ["video/*", "audio/*"]) else None

    def media_info(self, target: str) -> dict[str, Any] | None:
        p = self._media_file(target)
        if p is None:
            return None
        try:
            return media.probe(p)
        except ToolError:
            return None

    def media_url(self, target: str) -> str | None:
        """화면의 <video>/<audio>가 재생할 주소. 넣은 미디어 파일만 내보낸다."""
        p = self._media_file(target)
        return self._media.url(str(p)) if p else None

    def media_timeline(self, target: str) -> dict[str, Any]:
        """타임라인용 썸네일 띠(영상)와 파형(소리)."""
        info = self.media_info(target)
        if info is None:
            return {"thumbs": None, "peaks": []}
        return {"thumbs": media.thumbnails(target, info), "peaks": media.peaks(target, info)}

    # --- 작업 ---
    def run_tool(self, tool_id: str, inputs: list[str], options: dict[str, Any]) -> list[dict[str, Any]]:
        tool = self._registry.get(tool_id)
        inputs = [p for p in inputs if Path(p).exists()]
        # 받아쓰기의 '녹음하고 받아쓰기'는 파일 없이 마이크로 녹음부터 한다
        records = tool.manifest.get("records") and bool((options or {}).get("record"))
        if tool.manifest["inputs"] and not inputs and not tool.manifest.get("inputs_optional") and not records:
            raise ValueError("no_inputs")
        clean = normalize_options(tool.manifest, options)
        jobs = self._queue.submit(tool_id, inputs, clean)
        self._settings.touch_recent(tool_id)
        self._events.emit("settings", self._settings.all())
        return [j.to_dict() for j in jobs]

    def cancel_job(self, job_id: str) -> None:
        self._queue.cancel(job_id)

    def list_jobs(self) -> list[dict[str, Any]]:
        return self._queue.list()

    def clear_finished(self) -> None:
        self._queue.clear_finished()

    # --- 엔진 ---
    def engine_status(self) -> list[dict]:
        return updater.engine_status()

    def update_engines(self) -> dict:
        """yt-dlp·Deno를 최신으로. 받는 동안 'engine_update' 알림으로 진행률을 보낸다."""
        def progress(engine_id: str, got: int, total: int) -> None:
            self._events.emit("engine_update", {"engine": engine_id, "got": got, "total": total})

        result = updater.update_engines(progress)
        self._events.emit("engines", updater.engine_status())
        return result

    # --- 처음 쓸 때 받는 엔진(문서 도구) ---
    def _needed_engines(self, tool_id: str, options: dict[str, Any] | None) -> list[str]:
        tool = self._registry.get(tool_id)
        module = tool.load()
        needed = getattr(module, "needed_engines", None)
        clean = normalize_options(tool.manifest, options)
        return list(needed(clean)) if needed else list(tool.manifest["engines"])

    def missing_engines(self, tool_id: str, options: dict[str, Any] | None = None) -> list[dict]:
        """이 도구를 쓰려면 먼저 받아야 하는 엔진(이름·크기). 없으면 빈 목록."""
        return updater.missing(self._needed_engines(tool_id, options))

    def install_engines(self, tool_id: str, options: dict[str, Any] | None = None) -> dict:
        """뒤에서 받기 시작한다. 진행은 'engine_install', 끝나면 'engine_install_done' 알림."""
        needed = self._needed_engines(tool_id, options)

        def work() -> None:
            def progress(engine_id: str, got: int, total: int) -> None:
                self._events.emit("engine_install", {"engine": engine_id, "got": got, "total": total})

            result = updater.install_on_demand(needed, progress)
            self._events.emit("engine_install_done", {"tool_id": tool_id, **result})
            self._events.emit("engines", updater.engine_status())

        threading.Thread(target=work, daemon=True, name="engine-install").start()
        return {"started": True}

    # --- 문서 ---
    def pdf_thumbnails(self, target: str) -> dict:
        p = Path(target)
        if not (p.is_file() and p.suffix.lower() == ".pdf"):
            return {"error": "not_pdf", "count": 0, "pages": []}
        return pdf.thumbnails(p)

    def pdf_page_image(self, target: str, which: str | int = "last") -> dict | None:
        p = Path(target)
        return pdf.page_image(p, which) if p.is_file() and p.suffix.lower() == ".pdf" else None

    # --- 서명·도장 보관함(core/signatures) ---
    def signatures(self) -> list[dict]:
        from .core import signatures

        return signatures.listing()

    def signature_save(self, image: str) -> dict:
        from .core import signatures

        return signatures.save(image)

    def signature_export(self, image: str) -> dict:
        """서명·도장을 배경 없는 PNG로 저장할 곳을 묻고 저장한다. {"path"} 또는 {"error": canceled|bad_image|save_failed}"""
        from .core import signatures

        if self._window is None:
            return {"error": "canceled"}
        import webview

        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE, save_filename="서명.png", file_types=("PNG 그림 (*.png)",))
        if not chosen:
            return {"error": "canceled"}
        dest = chosen if isinstance(chosen, str) else chosen[0]
        try:
            return signatures.export(image, dest)
        except OSError:
            return {"error": "save_failed"}

    def signature_delete(self, sid: str) -> bool:
        from .core import signatures

        return signatures.delete(sid)

    def make_seal(self, text: str, shape: str = "circle") -> dict:
        from .core import signatures

        return signatures.make_seal(text, shape)

    def pick_stamp(self, remove_white: bool = True) -> str | None:
        """서명·도장 그림 파일을 골라 PNG(data URL)로. 흰 바탕은 투명하게."""
        if self._window is None:
            return None
        import webview

        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN, file_types=("그림 (*.png;*.jpg;*.jpeg;*.bmp;*.heic;*.webp)", "모든 파일 (*.*)")
        )
        if not chosen:
            return None
        try:
            return images.as_png_data_url(chosen[0], remove_white)
        except ToolError:
            return None

    def image_preview(self, tool_id: str, target: str, options: dict[str, Any] | None = None, size: int = 900) -> dict | None:
        """그림 도구의 미리보기: 결과를 작게 만들어 보여 준다(저장과 같은 계산). 옵션이 모자라면 원본 그대로."""
        p = Path(target)
        if not p.is_file():
            return None
        tool = self._registry.get(tool_id)
        try:
            img, _ = images.open_image(p)
        except ToolError:
            return None
        full = img.size
        img.thumbnail((size, size))
        module = tool.load()
        if options is not None and hasattr(module, "apply"):
            try:
                img = module.apply(img, normalize_options(tool.manifest, options))
            except ToolError:
                pass
        import base64
        import io

        buf = io.BytesIO()
        img.convert("RGBA").save(buf, "PNG") if "A" in img.getbands() else img.convert("RGB").save(buf, "JPEG", quality=85)
        mime = "png" if "A" in img.getbands() else "jpeg"
        return {"src": f"data:image/{mime};base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
                "width": full[0], "height": full[1]}

    def hwp_mode(self) -> dict:
        return {"mode": hwp.mode()}

    def doc_preview(self, target: str) -> str | None:
        """한글 파일 안의 첫 쪽 미리보기, 또는 PDF 첫 쪽 그림(변환 전후 비교용)."""
        p = Path(target)
        if not p.is_file():
            return None
        ext = p.suffix.lower()
        if ext in (".hwp", ".hwpx"):
            return hwp.preview_image(p)
        if ext == ".pdf":
            return pdf.first_page_image(p)
        return None

    # --- 이름 일괄 변경 ---
    def rename_preview(self, items: list[str], options: dict[str, Any]) -> list[dict[str, Any]]:
        """바뀔 이름 미리보기(실행할 때와 같은 계산)."""
        clean = normalize_options(self._registry.get("file_rename").manifest, options)
        existing = [p for p in items if Path(p).is_file()]
        if clean.get("mode") == "replace" and not clean.get("find"):
            return [{"old": p, "new": p, "changed": False} for p in existing]
        return rename.plan(existing, clean)

    def rename_undo(self) -> dict[str, Any]:
        return rename.undo()

    def rename_last(self) -> dict[str, Any] | None:
        record = rename.last()
        return {"time": record["time"], "count": len(record["items"])} if record else None

    # --- 화면 캡처 ---
    @contextlib.contextmanager
    def _out_of_shot(self):
        """찍는 동안 내 창이 사진에 안 나오게. 내 창도 다른 창도 그대로 두고 '캡처에서 빼기'만 잠깐 켠다
        (예전에는 내 창을 내렸는데, 창들이 내려갔다 올라오는 것이 불편했다). 켤 수 없는 옛 윈도우면 잠깐 내린다."""
        import time as _time

        from .core import capture

        win = self._window
        excluded = [h for h in (capture.own_windows(win.title) if win is not None else []) if capture.set_excluded(h, True)]
        minimized = win is not None and not excluded
        if minimized:
            win.minimize()
            _time.sleep(0.45)
        elif excluded:
            _time.sleep(0.12)  # 화면 합성기가 반영할 때까지
        try:
            yield
        finally:
            for h in excluded:
                capture.set_excluded(h, False)
            if minimized:
                win.restore()

    def _capture_result(self, img) -> dict[str, Any]:
        from .core import capture

        path = capture._save(img)
        return {"id": capture.item_id_of(path), "path": str(path), "url": self._media.url(str(path)),
                "width": img.width, "height": img.height}

    def capture_history(self, page: int = 1, per_page: int = 12) -> dict:
        """지난 캡처 한 쪽: 작은 그림 주소·찍은 때·크기·표시 개수, 전체 쪽 수"""
        from .core import capture

        h = capture.history(page, per_page)
        for item in h["items"]:
            item["thumb"] = self._media.url(item["thumb"])
        return h

    def capture_open(self, item_id: str) -> dict | None:
        """지난 캡처를 다시 열기: 원본 그림 + 저장해 둔 표시(되돌리기·다시 하기 목록 포함)"""
        from .core import capture

        item = capture.open_item(item_id)
        if item is not None:
            item["url"] = self._media.url(item["path"])
        return item

    def capture_save_marks(self, item_id: str, data: dict) -> bool:
        from .core import capture

        return capture.save_marks(item_id, data)

    def capture_delete(self, item_id: str) -> bool:
        from .core import capture

        return capture.delete_item(item_id)

    def capture_clear(self) -> int:
        from .core import capture

        return capture.clear_history()

    def capture_windows(self) -> list[dict]:
        from .core import capture

        return capture.windows(exclude_title=paths.APP_NAME)

    def capture_monitors(self) -> list[dict]:
        """연결된 모니터들(여러 대면 화면에서 '모든 화면'·'1번 화면'… 을 고를 수 있게)"""
        from .core import capture

        return capture.monitors()

    def capture(self, kind: str, hwnd: int | None = None, monitor: int | None = None) -> dict[str, Any] | None:
        """kind: full(화면 전체: 모니터가 여러 대면 모두 한 장으로, monitor 를 주면 그 모니터만) /
        region(끌어서 고르기, 주 모니터) / window(창). 취소하면 None.
        window 에 hwnd 가 없으면 덮개 화면에서 마우스를 올린 창(테두리)을 눌러 고른다."""
        from .core import capture

        with self._out_of_shot():
            if kind == "window":
                if not hwnd:
                    hwnd = capture.select_window_all("찍을 창에 마우스를 올리고 누르세요 · Esc 취소", exclude_title=paths.APP_NAME)
                img = capture.grab_window(int(hwnd)) if hwnd else None
            elif kind == "full":
                img = capture.grab(monitor=0 if monitor is None else int(monitor))
            elif kind == "region":  # 모니터가 여러 대면 모두에서 고를 수 있다
                img = capture.select_region_all("끌어서 찍을 곳을 고르세요 · Esc 취소")
            else:
                img = capture.grab()
        return self._capture_result(img) if img is not None else None

    def _hotkey_capture(self) -> None:
        from .core import capture

        img = capture.select_region_all("끌어서 찍을 곳을 고르세요 · Esc 취소")
        if img is None:
            return
        result = self._capture_result(img)
        if self._window is not None:
            self._window.restore()
            self._window.show()
        self._events.emit("capture", result)

    # --- AI 모델 ---
    def models_status(self) -> list[dict]:
        return updater.models_status()

    def delete_model(self, model_id: str) -> list[dict]:
        updater.delete_model(model_id)
        return updater.models_status()

    # --- QR코드·글자 수 ---
    def _tool_module(self, tool_id: str):
        return self._registry.get(tool_id).load()

    def qr_preview(self, options: dict[str, Any]) -> str | None:
        import base64
        import io

        clean = normalize_options(self._registry.get("qr_code").manifest, options)
        try:
            img = self._tool_module("qr_code").make_image(clean, size=320)
        except ToolError:
            return None
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    def qr_read(self, target: str) -> list[str]:
        try:
            return self._tool_module("qr_code").read_image(target) if Path(target).is_file() else []
        except ToolError:
            return []

    def read_text(self, target: str) -> str | None:
        p = Path(target)
        return self._tool_module("text_count").read_text(p) if p.is_file() else None

    def live_stop(self, job_id: str) -> bool:
        """실시간 방송 녹화를 끝내고 받은 데까지 저장한다(취소와 다름)."""
        stop = self._tool_module("media_download").LIVE_STOPS.get(job_id)
        if stop is None:
            return False
        stop.set()
        return True

    # --- 받아쓰기·자막: 말한 사람 이름 바꾸기 ---
    def speaker_names(self, target: str) -> list[str]:
        p = Path(target)
        return speech.speaker_names(p) if p.is_file() and p.suffix.lower() in (".txt", ".srt", ".docx") else []

    def rename_speakers(self, target: str, names: dict) -> bool:
        p = Path(target)
        if not (p.is_file() and p.suffix.lower() in (".txt", ".srt", ".docx")) or not isinstance(names, dict):
            return False
        return speech.rename_speakers(p, {str(k): str(v) for k, v in names.items()})

    # --- 맞춤법 교정(core/spellfix) ---
    def spell_check(self, text: str) -> dict:
        """{text, changes} 또는 {error}. 줄 묶음마다 'spell_progress' 알림({done, total})."""
        from .core import spellfix

        text = str(text or "")
        if not text.strip():
            return {"error": "spell_empty"}
        if len(text) > spellfix.MAX_CHARS:
            return {"error": "spell_too_long"}
        if engines.find("model_spellfix") is None:
            return {"error": "engine_missing"}
        cancel = self._spell_cancel = threading.Event()
        try:
            return spellfix.correct(text, lambda done, total: self._events.emit("spell_progress", {"done": done, "total": total}),
                                    cancel.is_set)
        except spellfix.Canceled:
            return {"error": "canceled"}

    def spell_cancel(self) -> None:
        cancel = getattr(self, "_spell_cancel", None)
        if cancel is not None:
            cancel.set()

    def spell_save(self, text: str, source: str | None = None) -> dict:
        """고친 글을 TXT로 저장: 불러온 파일이 있으면 '원래이름_교정.txt', 없으면 '맞춤법 교정 - 앞부분.txt'."""
        import re

        src = Path(source) if source else None
        if src is not None and src.is_file():
            folder = self._queue.output_dir_for(src)
            name = files.output_name(src, "교정", ".txt")
        else:
            folder = self._queue.output_dir_for(None, "downloads")
            head = re.sub(r'[\\/:*?"<>|\s]+', " ", str(text)[:20]).strip() or "글"
            name = f"맞춤법 교정 - {head}.txt"
        folder.mkdir(parents=True, exist_ok=True)
        out = files.unique_path(folder / name)
        out.write_text(str(text), encoding="utf-8")
        return {"path": str(out)}

    # --- 음성 읽기(core/tts, core/voice, core/voicemodels) ---
    def tts_voices(self) -> list[dict]:
        from .core import tts

        return tts.voices()

    def voice_models(self) -> list[dict]:
        from .core import voicemodels

        return voicemodels.listing()

    def voice_model_add(self) -> dict:
        """보이스 모델(.pth 나 그것이 든 .zip)을 골라 보관함에 넣는다."""
        from .core import voicemodels

        if self._window is None:
            return {"error": "canceled"}
        import webview

        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False,
            file_types=("보이스 모델 또는 인덱스 (*.pth;*.zip;*.index)", "모든 파일 (*.*)"))
        if not chosen:
            return {"error": "canceled"}
        return voicemodels.add(chosen[0])

    def voice_model_remove(self, name: str) -> list[dict]:
        from .core import voicemodels

        voicemodels.remove(name)
        return voicemodels.listing()

    def tts_preview(self, options: dict[str, Any]) -> dict:
        """앞의 한두 문장만 읽어 들려준다. {"url"} 또는 {"error": 코드}"""
        import uuid
        import wave

        import numpy as np

        from .core import engines as _engines

        tool = self._tool_module("text_speak")
        text = " ".join(tool.split_text(str(options.get("text") or ""), 150)[:1])
        if not text:
            return {"error": "tts_empty"}
        if any(_engines.find(e) is None for e in tool.needed_engines(options)):
            return {"error": "engine_missing"}  # 고른 목소리·보이스 모델에 필요한 모델을 아직 안 받음
        try:
            audio, sr = tool.synthesize(text, dict(options))
        except ToolError as exc:
            return {"error": exc.code}
        folder = paths.data_dir() / "tts-preview"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.wav"):
            old.unlink(missing_ok=True)
        out = folder / f"preview-{uuid.uuid4().hex[:8]}.wav"
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        return {"url": self._media.url(str(out))}

    # --- 마이크 녹음(core/micrec, 받아쓰기의 '녹음하고 받아쓰기') ---
    def mic_devices(self) -> list[dict]:
        from .core import recorder

        return recorder.audio_devices()

    def mic_pause(self) -> bool:
        """일시정지를 켜고 끈다. 바뀐 뒤 일시정지인지 돌려준다."""
        from .core import micrec

        return micrec.toggle_pause()

    def mic_stop(self) -> bool:
        """녹음을 끝낸다(곧바로 받아쓰기가 이어진다)."""
        from .core import micrec

        return micrec.request_stop()

    # --- 화면 녹화(core/recorder) ---
    def record_prepare(self) -> dict:
        """녹화 화면을 열 때: 쓸 인코더(그래픽카드 여부), 마이크 목록, 녹화할 수 있는 창"""
        from .core import capture, recorder

        title = self._window.title if self._window is not None else None
        return {"encoder": recorder.encoder_info(), "mics": recorder.audio_devices(),
                "windows": capture.windows(exclude_title=title), "recording": recorder.is_recording()}

    def record_pick_region(self) -> dict | None:
        """끌어서 녹화할 영역 고르기(모니터가 여러 대면 모두에서). 화면 전체 기준 실제 픽셀 (x, y, 너비, 높이)"""
        from .core import capture

        with self._out_of_shot():
            box = capture.select_box_all("끌어서 녹화할 곳을 고르세요 · Esc 취소")
        if box is None:
            return None
        x, y, w, h = box
        return {"x": x, "y": y, "w": w, "h": h}

    def record_pick_window(self) -> dict | None:
        """덮개 화면에서 녹화할 창 고르기(마우스를 올리면 테두리, 누르면 고름). {hwnd, w, h}"""
        from .core import capture

        title = self._window.title if self._window is not None else paths.APP_NAME
        with self._out_of_shot():
            hwnd = capture.select_window_all("녹화할 창에 마우스를 올리고 누르세요 · Esc 취소", exclude_title=title)
        rect = capture.window_rect(hwnd) if hwnd else None
        if not rect:
            return None
        return {"hwnd": int(hwnd), "w": rect[2], "h": rect[3]}

    def record_review(self, job_id: str, action: str, start: float = 0.0, end: float | None = None) -> bool:
        """녹화 확인 창의 결정: save(앞뒤 자르기 start·end 초) / again(버리고 다시 녹화) / discard(버리기)"""
        from .core import recorder

        return recorder.review_decide(job_id, action, start, end)

    def record_start(self) -> bool:
        """준비 상태에서 녹화 시작(3·2·1 뒤)"""
        from .core import recorder

        return recorder.request_start(countdown=True)

    def _record_bar(self, state: str, n: int = 0) -> None:
        import json as _json

        if self._recbar is not None:
            try:
                self._recbar.evaluate_js(f"window.setState && window.setState({_json.dumps(state)}, {int(n)})")
            except Exception:
                pass

    def record_stop(self) -> bool:
        from .core import recorder

        return recorder.request_stop()

    def _record_begin(self, kind: str, box: tuple[int, int, int, int] | None = None) -> None:
        from .core import capture, recbar, recframe, recorder

        if self._window is None:
            return
        self._window.minimize()
        if kind == "region" and box:
            self._recframe = recframe.show(box)  # 꿀캠처럼 녹화 영역 둘레에 테두리
        size = f"{box[2]}×{box[3]} · Ctrl+Alt+R" if box else "Ctrl+Alt+R"
        ready = not recorder.START.is_set()  # 바로 찍지 않고 [녹화 시작]을 기다리는지
        self._recbar = recbar.show(recorder.request_stop, "■ 끝내기", size, on_pause=recorder.toggle_pause,
                                   pause_label="Ⅱ 일시정지", resume_label="● 다시 시작", box=box if kind == "region" else None,
                                   on_start=recorder.request_start, ready=ready, ready_label="녹화 준비",
                                   go_label="● 녹화 시작", cancel_label="취소")
        self._rec_hotkey = capture.Hotkey(recorder.hotkey_action, key="R")  # 준비 중이면 시작, 녹화 중이면 끝내기
        if not self._rec_hotkey.start():
            self._rec_hotkey = None

    def _record_end(self) -> None:
        if self._recframe is not None:
            self._recframe.close()
            self._recframe = None
        if self._rec_hotkey is not None:
            self._rec_hotkey.stop()
            self._rec_hotkey = None
        if self._recbar is not None:
            try:
                self._recbar.destroy()
            except Exception:
                pass
            self._recbar = None
        if self._window is not None:
            self._window.restore()
            self._window.show()

    # --- 프로그램 강제 제거(core/uninstall) ---
    def uninstall_list(self) -> list[dict]:
        from dataclasses import asdict

        from .core import uninstall

        return [asdict(p) for p in uninstall.list_programs()]

    def uninstall_scan(self, program_id: str) -> dict:
        from dataclasses import asdict

        from .core import uninstall

        try:
            p, items = uninstall.scan(program_id)
        except LookupError:
            return {"error": "program_gone"}
        except PermissionError as exc:
            return {"error": "protected", "reason": str(exc)}
        return {"program": asdict(p), "items": [asdict(i) for i in items]}

    def uninstall_run(self, program_id: str) -> str:
        """정상 제거: 프로그램이 가진 제거 프로그램을 연다."""
        from .core import uninstall

        return uninstall.run_uninstaller(program_id)

    def uninstall_execute(self, program_id: str, chosen: list[str]) -> dict:
        """고른 남은 것을 지운다. 관리자 권한이 필요한 항목이 있으면 UAC 확인 창을 거친다."""
        from .core import uninstall

        try:
            p, items = uninstall.scan(program_id)
        except LookupError:
            return {"error": "program_gone"}
        except PermissionError as exc:
            return {"error": "protected", "reason": str(exc)}
        picked = [i for i in items if i.id in set(chosen)]
        if not picked:
            return {"error": "nothing_chosen"}
        backup = str(uninstall.backup_dir(p))
        if uninstall.needs_admin(picked):
            return uninstall.execute_elevated(program_id, [i.id for i in picked], backup)
        return uninstall.execute(program_id, [i.id for i in picked], backup)

    def diff_preview(self, targets: list[str], options: dict[str, Any]) -> dict:
        """파일 비교: 두 파일의 다른 점(화면에 바로 보여 줄 것)"""
        try:
            return self._tool_module("file_diff").preview(list(targets), dict(options or {}))
        except ToolError as exc:
            return {"error": exc.code, "params": exc.params}
        except OSError:
            return {"error": "unexpected", "params": {}}

    def encoding_preview(self, target: str) -> dict:
        """인코딩 고치기: 알아낸 인코딩과 앞부분(고친 뒤 모습)"""
        try:
            return self._tool_module("text_encoding").preview(target)
        except ToolError as exc:
            return {"error": exc.code}
        except OSError:
            return {"error": "unexpected"}

    # --- 자막 편집 ---
    def read_srt(self, target: str) -> list[dict] | None:
        p = Path(target)
        if not (p.is_file() and p.suffix.lower() == ".srt"):
            return None
        text = p.read_bytes().decode("utf-8-sig", "replace")
        return [{"start": c.start, "end": c.end, "text": c.text} for c in speech.parse_srt(text)]

    def save_srt(self, target: str, cues: list[dict]) -> bool:
        """자막 편집 화면에서 고친 내용으로 SRT를 다시 쓴다(앱이 만든 자막 파일)."""
        p = Path(target)
        if not (p.is_file() and p.suffix.lower() == ".srt"):
            return False
        clean = [speech.Cue(max(0.0, float(c["start"])), max(float(c["start"]), float(c["end"])), str(c["text"]).strip())
                 for c in cues if str(c.get("text", "")).strip()]
        p.write_text(speech.to_srt(clean), encoding="utf-8-sig")
        return True

    # --- 사진 날짜별 정리 ---
    def organize_preview(self, folder: str, options: dict[str, Any]) -> dict[str, Any]:
        p = Path(folder)
        if not p.is_dir():
            return {"total": 0, "folders": [], "root": ""}
        clean = normalize_options(self._registry.get("photo_organize").manifest, options)
        steps = organize.plan(p, clean)
        return {"total": len(steps), "folders": organize.summary(steps, p, clean["action"]),
                "root": str(organize.target_root(p, clean["action"]))}

    def organize_undo(self) -> dict[str, Any]:
        return organize.undo()

    # --- 다운로드 ---
    def download_info(self, text: str) -> dict[str, Any]:
        url = ytdlp.first_url(text)
        if not url:
            return {"error": "no_url", "update_retry": False}
        try:
            return {"url": url, **ytdlp.info(url)}
        except engines.EngineMissing as exc:
            return {"error": "engine_missing", "engine": exc.engine_id, "update_retry": False}
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return {"error": "dl_network", "detail": str(exc), "update_retry": False}

    def clipboard_status(self) -> dict:
        """클립보드에 그림·파일이 있는지([클립보드에서 가져오기] 단추를 보일지)"""
        return clipboard.status()

    def clipboard_inputs(self) -> list[str]:
        """Ctrl+V·[클립보드에서 가져오기]: 복사한 파일들, 또는 그림을 PNG 로 저장한 경로"""
        return clipboard.inputs()

    def capture_from_clipboard(self) -> dict[str, Any] | None:
        """화면 캡처: 클립보드 그림(또는 복사한 그림 파일)을 바로 열어 표시를 그린다(지난 캡처에도 남음)"""
        from PIL import Image

        got = clipboard.grab()
        img = None
        if isinstance(got, Image.Image):
            img = got
        elif isinstance(got, list):
            for p in got:
                try:
                    img, _ = images.open_image(p)
                    break
                except Exception:
                    continue
        if img is None:
            return None
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        return self._capture_result(img)

    def clipboard_url(self) -> str | None:
        """복사해 둔 글에 링크가 있으면 그 링크."""
        return ytdlp.first_url(clipboard.read_text())
