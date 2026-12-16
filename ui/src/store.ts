// 앱 전체 상태. 도구 화면에 넣은 파일·옵션·마지막 실행 묶음도 여기 두어서,
// 다른 도구로 갔다가 돌아와도 그대로 보이게 한다(작업 자체는 백엔드에서 계속 돈다).
import { useSyncExternalStore } from "react";
import { getApi, onBackendEvent } from "./bridge";
import { t } from "./i18n";
import { playSound } from "./lib/sound";
import type { Bootstrap, FileInfo, Job, Manifest, Settings } from "./types";

export type Route = { name: "home" } | { name: "tool"; id: string } | { name: "settings" } | { name: "guide" };

export interface Toast {
  id: number;
  text: string;
}

export interface State {
  boot: Bootstrap | null;
  bootError: boolean;
  settings: Settings | null;
  jobs: Record<string, Job>;
  route: Route;
  toolInputs: Record<string, FileInfo[]>;
  toolOptions: Record<string, Record<string, unknown>>;
  toolBatch: Record<string, string>;
  /** 마지막으로 실행할 때 보낸 옵션(끝난 뒤 설정을 바꿨는지 보려고) */
  toolRanWith: Record<string, Record<string, unknown>>;
  homeDrop: { files: FileInfo[]; tools: string[] } | null;
  trayOpen: boolean;
  toasts: Toast[];
  systemDark: boolean;
  /** 지금 화면에 적용된 밝기(윈도우 설정 따라가기를 풀어 낸 값) */
  mode: "light" | "dark";
}

let state: State = {
  boot: null,
  bootError: false,
  settings: null,
  jobs: {},
  route: { name: "home" },
  toolInputs: {},
  toolOptions: {},
  toolBatch: {},
  toolRanWith: {},
  homeDrop: null,
  trayOpen: false,
  toasts: [],
  systemDark: false,
  mode: "light",
};

const listeners = new Set<() => void>();

export function getState(): State {
  return state;
}

export function setState(patch: Partial<State> | ((s: State) => Partial<State>)): void {
  const next = typeof patch === "function" ? patch(state) : patch;
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 선택 함수는 상태 안의 값을 그대로 돌려줘야 한다(새 객체를 만들면 무한 렌더). */
export function useStore<T>(select: (s: State) => T): T {
  return useSyncExternalStore(subscribe, () => select(state));
}

export function toolById(id: string): Manifest | undefined {
  return state.boot?.tools.find((t) => t.id === id);
}

export function defaultOptions(tool: Manifest): Record<string, unknown> {
  return Object.fromEntries(tool.options.map((o) => [o.id, o.default]));
}

// ---- 동작 ----

let toastSeq = 1;
export function toast(text: string): void {
  const id = toastSeq++;
  setState((s) => ({ toasts: [...s.toasts, { id, text }] }));
  window.setTimeout(() => setState((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })), 4000);
}

export function navigate(route: Route): void {
  setState({ route, trayOpen: false });
  document.getElementById("main")?.scrollTo({ top: 0 });
}

export async function updateSettings(patch: Partial<Settings>): Promise<void> {
  // 화면은 바로 바꾸고(재시작 없이 적용), 저장은 백엔드가
  setState((s) => ({ settings: s.settings ? { ...s.settings, ...patch } : s.settings }));
  const api = await getApi();
  const saved = await api.set_settings(patch);
  setState({ settings: saved });
}

export async function toggleFavorite(toolId: string): Promise<void> {
  const api = await getApi();
  setState({ settings: await api.toggle_favorite(toolId) });
}

export async function addInputs(toolId: string, paths: string[]): Promise<void> {
  if (!paths.length) return;
  const api = await getApi();
  const accepted = await api.filter_inputs(toolId, paths);
  const rejected = paths.length - accepted.length;
  if (rejected > 0) toast(t("tool.rejected", { count: rejected }));
  const infos = await api.describe_files(accepted);
  if (!infos.length) return;
  const tool = toolById(toolId);
  setState((s) => {
    // 이미 끝난 결과가 있으면 새 일로 본다: [새로 하기]를 누르지 않아도 전 파일·결과를 치우고 새 파일만
    const fresh = isFinished(s, toolId);
    const current = fresh ? [] : (s.toolInputs[toolId] ?? []);
    const known = new Set(current.map((f) => f.path));
    let merged = [...current, ...infos.filter((f) => !known.has(f.path))];
    if (tool && !tool.multi) merged = merged.slice(-1);
    const toolBatch = { ...s.toolBatch };
    if (fresh) delete toolBatch[toolId];
    return { toolInputs: { ...s.toolInputs, [toolId]: merged }, toolBatch };
  });
}

/** 이 도구의 마지막 실행이 다 끝났는지(결과를 보여 주는 중) */
export function isFinished(s: State, toolId: string): boolean {
  const batch = s.toolBatch[toolId];
  if (!batch) return false;
  return Object.values(s.jobs).every((j) => j.batch !== batch || ["done", "failed", "canceled"].includes(j.state));
}

export function removeInput(toolId: string, path?: string): void {
  setState((s) => ({
    toolInputs: {
      ...s.toolInputs,
      [toolId]: path ? (s.toolInputs[toolId] ?? []).filter((f) => f.path !== path) : [],
    },
  }));
}

export function moveInput(toolId: string, from: number, to: number): void {
  setState((s) => {
    const list = [...(s.toolInputs[toolId] ?? [])];
    if (from < 0 || from >= list.length || to < 0 || to >= list.length) return {};
    const [item] = list.splice(from, 1);
    list.splice(to, 0, item);
    return { toolInputs: { ...s.toolInputs, [toolId]: list } };
  });
}

export function setOption(toolId: string, key: string, value: unknown): void {
  setState((s) => ({
    toolOptions: { ...s.toolOptions, [toolId]: { ...(s.toolOptions[toolId] ?? {}), [key]: value } },
  }));
}

/** extra: 이번 실행에만 덧붙이는 옵션(예: 받아쓰기의 record: 파일 대신 마이크로 녹음부터) */
export async function runTool(toolId: string, extra?: Record<string, unknown>): Promise<void> {
  const tool = toolById(toolId);
  if (!tool) return;
  const inputs = (state.toolInputs[toolId] ?? []).map((f) => f.path);
  const options = { ...defaultOptions(tool), ...(state.toolOptions[toolId] ?? {}), ...(extra ?? {}) };
  const api = await getApi();
  const created = await api.run_tool(toolId, inputs, options);
  if (!created.length) return;
  setState((s) => ({
    toolBatch: { ...s.toolBatch, [toolId]: created[0].batch },
    toolRanWith: { ...s.toolRanWith, [toolId]: options },
    jobs: { ...s.jobs, ...Object.fromEntries(created.map((j) => [j.id, s.jobs[j.id] ?? j])) },
  }));
}

export function resetTool(toolId: string): void {
  setState((s) => {
    const toolBatch = { ...s.toolBatch };
    delete toolBatch[toolId];
    return { toolBatch, toolInputs: { ...s.toolInputs, [toolId]: [] } };
  });
}

export async function cancelJob(id: string): Promise<void> {
  await (await getApi()).cancel_job(id);
}

export async function passTo(toolId: string, paths: string[]): Promise<void> {
  navigate({ name: "tool", id: toolId });
  resetTool(toolId);
  await addInputs(toolId, paths);
}

/** 클립보드에서 넣기(Ctrl+V·[클립보드에서 가져오기]): 도구 화면이면 그 도구에, 홈이면 끌어다 놓기처럼 추천.
 * 화면 캡처는 클립보드 그림을 바로 열어 표시를 그릴 수 있게. 넣을 것이 없으면 false */
export async function pasteFromClipboard(): Promise<boolean> {
  const api = await getApi();
  const route = state.route;
  if (route.name === "tool" && route.id === "screen_capture") {
    const shot = await api.capture_from_clipboard();
    if (!shot) {
      toast(t("clipboard.empty"));
      return false;
    }
    resetTool("screen_capture");
    setOption("screen_capture", "shot", shot.path);
    setOption("screen_capture", "shot_url", shot.url);
    setOption("screen_capture", "shot_id", shot.id ?? "");
    return true;
  }
  if (route.name === "tool" && !(toolById(route.id)?.inputs.length ?? 0)) return false;
  if (route.name !== "tool" && route.name !== "home") return false;
  const paths = await api.clipboard_inputs();
  if (!paths.length) {
    toast(t("clipboard.empty"));
    return false;
  }
  await handleDrop(paths);
  return true;
}

async function handleDrop(paths: string[]): Promise<void> {
  const route = state.route;
  if (route.name === "tool") {
    await addInputs(route.id, paths);
    return;
  }
  const api = await getApi();
  const [files, tools] = await Promise.all([api.describe_files(paths), api.recommend(paths)]);
  setState({ homeDrop: { files, tools } });
  navigate({ name: "home" });
}

function batchFinished(job: Job, jobs: Record<string, Job>): boolean {
  return Object.values(jobs)
    .filter((j) => j.batch === job.batch)
    .every((j) => j.state === "done" || j.state === "failed" || j.state === "canceled");
}

export async function start(): Promise<void> {
  onBackendEvent((event) => {
    switch (event.kind) {
      case "job": {
        const prev = state.jobs[event.payload.id];
        setState((s) => ({ jobs: { ...s.jobs, [event.payload.id]: event.payload } }));
        const job = event.payload;
        if (prev?.state !== job.state && (job.state === "done" || job.state === "failed")) {
          if (state.settings?.sound && batchFinished(job, state.jobs)) {
            const anyFailed = Object.values(state.jobs).some((j) => j.batch === job.batch && j.state === "failed");
            playSound(anyFailed ? "fail" : "done");
          }
        }
        break;
      }
      case "jobs":
        setState({ jobs: Object.fromEntries(event.payload.map((j) => [j.id, j])) });
        break;
      case "settings":
        setState({ settings: event.payload });
        break;
      case "drop":
        void handleDrop(event.payload.paths);
        break;
      case "capture":
        navigate({ name: "tool", id: "screen_capture" });
        resetTool("screen_capture");
        setOption("screen_capture", "shot", event.payload.path);
        setOption("screen_capture", "shot_url", event.payload.url);
        setOption("screen_capture", "shot_id", event.payload.id ?? "");
        break;
      case "hotkey":
        if (!event.payload.ok) toast(t("capture.hotkeyBusy"));
        break;
    }
  });
  try {
    const api = await getApi();
    const boot = await api.bootstrap();
    setState({
      boot,
      settings: boot.settings,
      systemDark: boot.system.dark,
      jobs: Object.fromEntries(boot.jobs.map((j) => [j.id, j])),
    });
    if (boot.open?.length) void handleDrop(boot.open);
  } catch {
    setState({ bootError: true });
  }
}
