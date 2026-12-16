// 개발용 가짜 백엔드. 브라우저에서 `npm run dev` 화면만 볼 때 쓴다(빌드에는 들어가지 않음).
// 실제 동작은 app/api.py 가 기준이다.
import light from "../../../themes/light.json";
import dark from "../../../themes/dark.json";
import accents from "../../../themes/accents.json";
import palettes from "../../../themes/palettes.json";
import fonts from "../../../themes/fonts.json";
import face from "../../../assets/character/face.svg?url";
import hello from "../../../assets/character/hello.svg?url";
import idle from "../../../assets/character/idle.svg?url";
import working from "../../../assets/character/working.svg?url";
import done from "../../../assets/character/done.svg?url";
import fail from "../../../assets/character/fail.svg?url";
import type { Api, Bootstrap, FileInfo, Job, Manifest, Settings, Themes } from "../types";

const categories = [
  { id: "download", name: "다운로드", icon: "download" },
  { id: "video", name: "영상", icon: "video" },
  { id: "audio", name: "오디오", icon: "audio" },
  { id: "document", name: "문서 (PDF·한글)", icon: "document" },
  { id: "image", name: "이미지·화면", icon: "image" },
  { id: "speech", name: "음성·자막", icon: "speech" },
  { id: "files", name: "파일 정리", icon: "files" },
  { id: "etc", name: "기타", icon: "etc" },
];

// 실제 도구 매니페스트를 그대로 읽는다
const mockShots: { id: string; url: string; created: number; marks: unknown[]; past: unknown[][]; future: unknown[][] }[] = [];
const manifests = import.meta.glob("../../../app/tools/*/manifest.json", { eager: true, import: "default" });
const tools = Object.values(manifests).map((m) => ({ batch: "each", order: 100, description: "", options: [], ...(m as object) })) as unknown as Manifest[];
const sampleVideo = new URL("../../../tests/fixtures/media/가족 여행 🎉.mp4", import.meta.url).href;
const sampleAudio = new URL("../../../tests/fixtures/media/노래 샘플.mp3", import.meta.url).href;
const isAudio = (p: string) => /\.(mp3|wav|m4a|flac|ogg)$/i.test(p);

let settings: Settings = {
  theme: "system", palette: "default", font: "pretendard", accent: "theme", character: true, motion: true, sound: false,
  output_mode: "beside", output_folder: "", download_folder: "", favorites: [], recents: [], notices_seen: [], capture_hotkey: false, pet_count: 0,
};

const jobs = new Map<string, Job>();
let seq = 1;
const running = new Set<string>();
const waiting: Job[] = [];

function emit(kind: string, payload: unknown) {
  window.dispatchEvent(new CustomEvent("mh", { detail: { kind, payload } }));
}

function describe(path: string): FileInfo {
  const name = path.split(/[\\/]/).pop() ?? path;
  return { path, name, size: 1234567, mime: "application/octet-stream", is_dir: false };
}

function pump() {
  while (running.size < 2 && waiting.length) {
    const job = waiting.shift()!;
    running.add(job.id);
    job.state = "running";
    job.started = Date.now() / 1000;
    emit("job", { ...job });
    const total = Number(job.options.seconds ?? 10) * 1000;
    const start = Date.now();
    const timer = window.setInterval(() => {
      if (job.state !== "running") return window.clearInterval(timer);
      const p = Math.min(1, (Date.now() - start) / total);
      job.progress = p;
      job.eta = Math.round(((total - (Date.now() - start)) / 1000) * 10) / 10;
      job.message = { code: "demo_waiting", params: { left: Math.round((total - (Date.now() - start)) / 1000) } };
      if (job.options.outcome === "fail" && p >= 0.5) {
        finish(job, "failed");
        job.error = { code: "demo_failed", detail: "", params: {} };
      } else if (p >= 1) {
        job.outputs = [job.inputs[0].replace(/(\.[^.\\/]+)?$/, "_시험.txt")];
        finish(job, "done");
      }
      emit("job", { ...job });
      if (job.state !== "running") window.clearInterval(timer);
    }, 200);
  }
}

// 받아쓰기의 '녹음하고 받아쓰기': 끝내기 전까지 녹음 중(시간·소리 크기), 끝내면 받아쓰기로 넘어간다
const mic = { job: null as Job | null, paused: false, stop: false };

function mockRecording(tool: Manifest, batch: string, options: Record<string, unknown>): Job {
  const job: Job = {
    id: `j${seq++}`, tool_id: tool.id, tool_name: tool.name, inputs: ["C:\\Users\\나\\Documents\\미니프로그램천국\\녹음 2026-12-16 14-00.wav"],
    options, batch, state: "running", progress: 0, eta: null, message: { code: "mic_starting", params: {} },
    outputs: [], error: null, created: Date.now() / 1000, started: Date.now() / 1000, finished: null,
  };
  jobs.set(job.id, job);
  Object.assign(mic, { job, paused: false, stop: false });
  let recorded = 0;
  let last = Date.now();
  const timer = window.setInterval(() => {
    if (job.state !== "running") return window.clearInterval(timer);
    const now = Date.now();
    if (!mic.paused) recorded += (now - last) / 1000;
    last = now;
    const s = Math.floor(recorded);
    const time = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    if (!mic.stop) {
      const level = mic.paused ? 0 : Math.round((0.35 + 0.45 * Math.abs(Math.sin(now / 300))) * 100) / 100;
      job.message = { code: mic.paused ? "mic_paused" : "mic_recording", params: { time, level } };
      emit("job", { ...job });
      return;
    }
    window.clearInterval(timer);
    mic.job = null;
    job.inputs = [job.inputs[0].replace(/\.wav$/, ".m4a")];
    const start = Date.now();
    const work = window.setInterval(() => {
      if (job.state !== "running") return window.clearInterval(work);
      job.progress = Math.min(1, (Date.now() - start) / 6000);
      job.message = { code: "stt_listening", params: {} };
      if (job.progress >= 1) {
        job.outputs = [job.inputs[0], job.inputs[0].replace(/\.m4a$/, "_받아쓰기.txt")];
        finish(job, "done");
        window.clearInterval(work);
      }
      emit("job", { ...job });
    }, 200);
  }, 250);
  emit("job", { ...job });
  return { ...job };
}

function finish(job: Job, state: Job["state"]) {
  job.state = state;
  job.finished = Date.now() / 1000;
  job.eta = null;
  job.message = null;
  running.delete(job.id);
  window.setTimeout(pump, 0);
}

export function createMockApi(): Api {
  return {
    async bootstrap(): Promise<Bootstrap> {
      return {
        app: { name: "미니프로그램천국", version: "0.1.0-dev", maker: { name: "chosikdongmul", mark: null } },
        categories,
        tools,
        tool_errors: [],
        settings,
        themes: { light, dark, accents, palettes: palettes.palettes as Themes["palettes"], fonts: fonts.fonts },
        characters: {
          face: { src: face }, hello: { src: hello }, idle: { src: idle },
          working: { src: working }, done: { src: done }, fail: { src: fail },
        },
        jobs: [...jobs.values()],
        system: { dark: window.matchMedia("(prefers-color-scheme: dark)").matches },
      };
    },
    async set_titlebar() {
      return false;
    },
    async system_theme() {
      return { dark: window.matchMedia("(prefers-color-scheme: dark)").matches };
    },
    async set_settings(patch) {
      settings = { ...settings, ...patch };
      emit("settings", settings);
      return settings;
    },
    async toggle_favorite(id) {
      const fav = settings.favorites.includes(id)
        ? settings.favorites.filter((f) => f !== id)
        : [...settings.favorites, id];
      return this.set_settings({ favorites: fav });
    },
    async download_folder() {
      return settings.download_folder || "C:\Users\나\Downloads";
    },
    async mark_notice(id) {
      return this.set_settings({ notices_seen: [...settings.notices_seen, id] });
    },
    async describe_files(paths) {
      return paths.map(describe);
    },
    async recommend(paths) {
      return paths.length ? tools.map((t) => t.id) : [];
    },
    async filter_inputs(_id, paths) {
      return paths;
    },
    async pick_files() {
      return [`C:\\Users\\나\\Videos\\가족 여행 🎉 ${seq++}.mp4`];
    },
    async pick_folder() {
      return "C:\\Users\\나\\Documents\\결과";
    },
    async open_folder() {
      return true;
    },
    async open_file() {
      return true;
    },
    async run_tool(toolId, inputs, options) {
      const tool = tools.find((t) => t.id === toolId)!;
      const batch = `b${seq++}`;
      if (!inputs.length && options.record) return [mockRecording(tool, batch, options)];
      const created = inputs.map((p) => {
        const job: Job = {
          id: `j${seq++}`, tool_id: toolId, tool_name: tool.name, inputs: [p], options, batch,
          state: "queued", progress: 0, eta: null, message: null, outputs: [], error: null,
          created: Date.now() / 1000, started: null, finished: null,
        };
        jobs.set(job.id, job);
        waiting.push(job);
        emit("job", { ...job });
        return job;
      });
      settings = { ...settings, recents: [toolId, ...settings.recents.filter((r) => r !== toolId)].slice(0, 8) };
      emit("settings", settings);
      pump();
      return created.map((j) => ({ ...j }));
    },
    async cancel_job(id) {
      const job = jobs.get(id);
      if (!job || ["done", "failed", "canceled"].includes(job.state)) return;
      const i = waiting.indexOf(job);
      if (i >= 0) waiting.splice(i, 1);
      if (job.state === "running") finish(job, "canceled");
      else {
        job.state = "canceled";
        job.finished = Date.now() / 1000;
      }
      emit("job", { ...job });
    },
    async list_jobs() {
      return [...jobs.values()];
    },
    async clear_finished() {
      for (const [id, j] of jobs) if (["done", "failed", "canceled"].includes(j.state)) jobs.delete(id);
      emit("jobs", [...jobs.values()]);
    },
    async media_info(path) {
      const audio = isAudio(path);
      return {
        duration: audio ? 5 : 6, has_video: !audio, has_audio: true, width: audio ? null : 640, height: audio ? null : 360,
        fps: audio ? null : 30, vcodec: audio ? null : "h264", acodec: audio ? "mp3" : "aac", sample_rate: 44100, channels: 2,
      };
    },
    async media_url(path) {
      return isAudio(path) ? sampleAudio : sampleVideo;
    },
    async media_timeline(path) {
      const peaks = Array.from({ length: 300 }, (_, i) => Math.abs(Math.sin(i / 9)) * (0.3 + 0.6 * Math.abs(Math.sin(i / 47))));
      return { thumbs: null, peaks: isAudio(path) ? peaks : [] };
    },
    async download_info(text) {
      const url = text.match(/https?:\/\/\S+/)?.[0];
      if (!url) return { error: "no_url" };
      if (url.includes("fail")) return { error: "dl_failed", update_retry: true };
      if (url.includes("live")) {
        return { url, kind: "video", title: "24시간 음악 방송 2026-11-27 15:05", channel: "Lofi", duration: null, thumbnail: null, heights: [1080, 720], live: true };
      }
      if (url.includes("list=")) {
        return {
          url, kind: "playlist", title: "블렌더 데모 모음", channel: "Blender", count: 12,
          entries: [{ title: "첫 번째 영상", duration: 180 }, { title: "두 번째 영상", duration: 95 }], thumbnail: null, heights: [],
        };
      }
      return { url, kind: "video", title: "Big Buck Bunny", channel: "Blender", duration: 597, thumbnail: null, heights: [1080, 720, 480] };
    },
    async live_stop() {
      return true;
    },
    async clipboard_url() {
      return "https://www.youtube.com/watch?v=YE7VzlLtp-4";
    },
    async missing_engines() {
      return [];
    },
    async install_engines() {
      return { started: true };
    },
    async pdf_thumbnails() {
      return { count: 3, pages: [] };
    },
    async hwp_mode() {
      return { mode: "basic" as const };
    },
    async doc_preview() {
      return null;
    },
    async rename_preview(paths) {
      return paths.map((p, i) => ({ old: p, new: p.replace(/[^\\]+(\.[^.]+)$/, `새이름_${String(i + 1).padStart(2, "0")}$1`), changed: true }));
    },
    async rename_undo() {
      return { ok: true, restored: 1, skipped: 0 };
    },
    async rename_last() {
      return null;
    },
    async pdf_page_image() {
      return null;
    },
    async pick_stamp() {
      return null;
    },
    async signatures() {
      return [];
    },
    async signature_save() {
      return { id: "mock" };
    },
    async signature_export() {
      return { path: "C:\\Users\\나\\Desktop\\서명.png" };
    },
    async signature_delete() {
      return true;
    },
    async make_seal() {
      return { error: "seal_empty" };
    },
    async image_preview() {
      return null;
    },
    async models_status() {
      return [];
    },
    async delete_model() {
      return [];
    },
    async capture() {
      // 개발 화면용 가짜 캡처(창 모양 그림)
      const c = document.createElement("canvas");
      c.width = 1280;
      c.height = 720;
      const g = c.getContext("2d")!;
      g.fillStyle = "#dfe6ee";
      g.fillRect(0, 0, 1280, 720);
      g.fillStyle = "#ffffff";
      g.fillRect(80, 60, 1120, 600);
      g.fillStyle = "#3b6fd8";
      g.fillRect(80, 60, 1120, 48);
      g.fillStyle = "#c9d3df";
      for (let i = 0; i < 8; i++) g.fillRect(120, 150 + i * 56, 700 - i * 40, 22);
      const id = `20261127-${String(mockShots.length).padStart(6, "0")}-abcdef`;
      const url = c.toDataURL("image/png");
      mockShots.unshift({ id, url, created: Date.now() / 1000, marks: [], past: [], future: [] });
      return { id, path: "C:\mock\capture.png", url, width: 1280, height: 720 };
    },
    async capture_monitors() {
      return [
        { index: 1, left: 0, top: 0, width: 2560, height: 1440, primary: true, name: "" },
        { index: 2, left: 2560, top: 0, width: 1920, height: 1080, primary: false, name: "" },
      ];
    },
    async capture_history(page: number, perPage = 12) {
      const pages = Math.max(1, Math.ceil(mockShots.length / perPage));
      const p = Math.min(Math.max(1, page), pages);
      const items = mockShots.slice((p - 1) * perPage, p * perPage).map((s) => ({ id: s.id, thumb: s.url, created: s.created, width: 1280, height: 720, marks: s.marks.length }));
      return { items, total: mockShots.length, page: p, pages, per_page: perPage, keep: { max: 200, days: 90 } };
    },
    async capture_open(id: string) {
      const s = mockShots.find((x) => x.id === id);
      return s ? { id, path: "C:\mock\capture.png", url: s.url, width: 1280, height: 720, marks: s.marks, past: s.past, future: s.future } : null;
    },
    async capture_save_marks(id: string, data: { marks: unknown[]; past: unknown[][]; future: unknown[][] }) {
      const s = mockShots.find((x) => x.id === id);
      if (s) Object.assign(s, data);
      return !!s;
    },
    async capture_delete(id: string) {
      const i = mockShots.findIndex((x) => x.id === id);
      if (i >= 0) mockShots.splice(i, 1);
      return i >= 0;
    },
    async capture_clear() {
      const n = mockShots.length;
      mockShots.length = 0;
      return n;
    },
    async capture_windows() {
      return [];
    },
    async organize_preview() {
      return { total: 0, folders: [], root: "" };
    },
    async organize_undo() {
      return { ok: true, restored: 0, skipped: 0 };
    },
    async qr_preview() {
      return null;
    },
    async qr_read() {
      return [];
    },
    async open_maker_page() {
      return true;
    },
    async guide() {
      // 화면 보기용 짧은 예시(실제 글은 앱에서 guide/guide.md 를 읽는다)
      const p = (t: string) => ({ type: "p" as const, spans: [{ t }] });
      return {
        title: "미니 프로그램 천국 사용 설명서",
        intro: [p("개발 화면용 예시 글이에요.")],
        sections: [
          {
            id: "s1", name: "시작하기", subtitle: "찾고, 끌어다 놓기", blocks: [],
            items: [{
              title: "자르기 — 구간 고르기", images: [], caption: "그림 설명", tool: "media_trim",
              blocks: [{ type: "steps" as const, items: [[{ t: "파일을 넣어요." }], [{ t: "[실행]을 눌러요." }]] },
                { type: "tip" as const, label: "단축키", spans: [{ t: "Space", k: true }, { t: " 재생" }] }],
            }],
          },
        ],
        footer: [p("만든 사람")],
        problems: [],
      };
    },
    async guide_image() {
      return null;
    },
    async guide_document() {
      return null;
    },
    async speaker_names() {
      return [];
    },
    async rename_speakers() {
      return true;
    },
    async spell_check(text: string) {
      // 화면 보기용: 몇 가지 흔한 실수만 고친 척한다
      const fixes: [string, string, "space" | "spell"][] = [["할께요", "할게요", "spell"], ["먹을수", "먹을 수", "space"], ["안할", "안 할", "space"]];
      const changes = [];
      for (const [b, a, kind] of fixes) {
        const i = text.indexOf(b);
        if (i >= 0) changes.push({ start: i, end: i + b.length, before: b, after: a, kind });
      }
      changes.sort((x, y) => x.start - y.start);
      return { text, changes };
    },
    async spell_cancel() {},
    async spell_save() {
      return { path: "C:\Users\me\Downloads\맞춤법 교정.txt" };
    },
    async read_text() {
      return null;
    },
    async tts_voices() {
      return [{ name: "Microsoft Heami Desktop", lang: "ko-KR" }];
    },
    async voice_models() {
      return [{ name: "예시 목소리", path: "", size_mb: 54, has_index: true }];
    },
    async voice_model_add() {
      return { error: "canceled" };
    },
    async voice_model_remove() {
      return [];
    },
    async tts_preview() {
      return { error: "tts_failed" };
    },
    async record_prepare() {
      return { encoder: { id: "qsv", name: "Intel Quick Sync", gpu: true }, mics: [{ id: "mic1", name: "마이크 배열" }], windows: [{ hwnd: 1, title: "메모장" }], recording: false };
    },
    async record_pick_window() {
      return { hwnd: 1, w: 1280, h: 720 };
    },
    async record_pick_region() {
      return { x: 100, y: 100, w: 1280, h: 720 };
    },
    async clipboard_status() {
      return { image: false, files: false };
    },
    async clipboard_inputs() {
      return [];
    },
    async capture_from_clipboard() {
      return null;
    },
    async record_start() {
      return true;
    },
    async record_review() {
      return true;
    },
    async mic_devices() {
      return [
        { id: "마이크 배열(Realtek)", name: "마이크 배열(Realtek(R) Audio)" },
        { id: "헤드셋 마이크", name: "헤드셋 마이크(USB)" },
      ];
    },
    async mic_pause() {
      mic.paused = !mic.paused;
      return mic.paused;
    },
    async mic_stop() {
      if (!mic.job) return false;
      mic.stop = true;
      return true;
    },
    async record_stop() {
      return true;
    },
    async uninstall_list() {
      return [
        { id: "HKLM64\\demo1", name: "예시 사진 편집기", version: "3.2", publisher: "예시 회사", location: "C:\\Program Files\\예시 사진 편집기", size_kb: 204800, date: "2025-03-02", scope: "machine" as const, problems: ["uninstaller_missing", "folder_missing"], protected: "" },
        { id: "HKLM64\\demo2", name: "Microsoft Visual C++ 2015-2022 Redistributable", version: "14.4", publisher: "Microsoft Corporation", location: "", size_kb: 20000, date: "2025-01-10", scope: "machine" as const, problems: [], protected: "system" },
        { id: "HKCU\\demo3", name: "예시 메모장", version: "1.0", publisher: "", location: "C:\\Users\\나\\AppData\\Local\\Programs\\예시 메모장", size_kb: 5120, date: "", scope: "user" as const, problems: [], protected: "" },
      ];
    },
    async uninstall_scan() {
      return {
        items: [
          { id: "key", kind: "uninstall_key" as const, target: "HKLM64\\demo1", display: "HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\demo1", default: true, admin: true, size: 0 },
          { id: "lnk0", kind: "shortcut" as const, target: "C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\\예시 사진 편집기.lnk", display: "C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\\예시 사진 편집기.lnk", default: true, admin: true, size: 0 },
          { id: "data0", kind: "data_folder" as const, target: "C:\\Users\\나\\AppData\\Roaming\\예시 사진 편집기", display: "C:\\Users\\나\\AppData\\Roaming\\예시 사진 편집기", default: false, admin: false, size: 1048576 },
        ],
      };
    },
    async uninstall_run() {
      return "ok";
    },
    async uninstall_execute(_id, chosen) {
      return { results: chosen.map((id) => ({ id, kind: "uninstall_key" as const, target: id, display: id, default: true, admin: false, size: 0, outcome: "ok" })), backup: "C:\\Users\\나\\AppData\\Roaming\\MiniHeaven\\제거 백업" };
    },
    async diff_preview(paths) {
      // 화면 개발용 예시: 글 파일 비교 결과(엑셀 파일이면 엑셀 시트 비교)
      const names = paths.map((p) => p.split("\\").pop() ?? p);
      if (/\.xlsx?$/i.test(paths[0] ?? "")) return mockExcelDiff(names);
      return {
        kind: "text" as const,
        same: false,
        names,
        stats: { changed: 1, added: 1, removed: 1 },
        rows: [
          { t: "skip" as const, count: 12 },
          { t: "same" as const, a: 13, b: 13, text: "참석: 김영희, 이철수" },
          { t: "change" as const, a: 14, b: 14, sa: [["예산: ", false], ["300", true], ["만 원", false]] as [string, boolean][], sb: [["예산: ", false], ["450", true], ["만 원", false]] as [string, boolean][] },
          { t: "del" as const, a: 15, text: "결론: 다음에 다시 논의" },
          { t: "add" as const, b: 15, text: "결론: 승인" },
          { t: "same" as const, a: 16, b: 16, text: "다음 회의: 금요일 오후 2시" },
          { t: "skip" as const, count: 40 },
        ],
      };
    },
    async encoding_preview() {
      return { encoding: "CP949 (EUC-KR)", repaired: false, lines: ["name,age"] };
    },
    async read_srt() {
      return null;
    },
    async save_srt() {
      return true;
    },
    async engine_status() {
      return [
        { id: "ffmpeg", name: "FFmpeg", version: null, bundled: true },
        { id: "yt-dlp", name: "yt-dlp", version: "2026.11.20", bundled: true },
      ];
    },
    async update_engines() {
      await new Promise((r) => setTimeout(r, 800));
      return { ok: true, updated: [], current: [] };
    },
  };
}

function mockExcelDiff(names: string[]) {
  const people = Array.from({ length: 60 }, (_, i) => [`직원${i + 1}`, i % 3 ? "영업" : "개발", String(3000000 + i * 10000), "2022-01-01"]);
  const grid: import("../types").DiffGridRow[] = [{ t: "same", a: 1, b: 1, c: ["이름", "부서", "월급", "입사일"] }];
  let b = 2;
  people.forEach((r, i) => {
    const a = i + 2;
    if (i === 3) grid.push({ t: "add", b: b++, cb: ["최신입", "영업", "2600000", "2026-02-01"] });
    if (i === 7) return void grid.push({ t: "del", a, ca: r });
    if (i === 12 || i === 40) {
      const nb = [...r];
      nb[i === 12 ? 2 : 1] = i === 12 ? "3500000" : "마케팅";
      return void grid.push({ t: "change", a, b: b++, ca: r, cb: nb, d: [i === 12 ? 2 : 1] });
    }
    grid.push({ t: "same", a, b: b++, c: r });
  });
  grid.push({ t: "add", b: b++, cb: ["직원99", "개발", "3100000", "2026-02-10"] });
  return {
    kind: "excel" as const,
    same: false,
    names,
    total: 7,
    sheets: [
      { name: "직원", status: "changed" as const, changes: [], more: 0, count: 5, cols: 4, grid },
      { name: "메모", status: "changed" as const, changes: [], more: 0, count: 1, cols: 1, grid: [{ t: "change" as const, a: 1, b: 1, ca: ["1월 기준"], cb: ["2월 기준"], d: [0] }] },
      { name: "요약", status: "same" as const, changes: [], more: 0, count: 0, cols: 2, grid: [{ t: "same" as const, a: 1, b: 1, c: ["부서", "인원"] }] },
      { name: "부서", status: "added" as const, changes: [], more: 0, count: 1, cols: 1, grid: [{ t: "add" as const, b: 1, cb: ["영업"] }, { t: "add" as const, b: 2, cb: ["개발"] }] },
    ],
  };
}
