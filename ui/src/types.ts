export type OptionType = "select" | "number" | "toggle" | "text" | "segments" | "pages" | "image" | "box" | "rects";

export interface OptionDef {
  id: string;
  type: OptionType;
  label: string;
  default?: unknown;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  help?: string;
  advanced?: boolean;
  choices?: { value: string; label: string }[];
  /** 다른 옵션 값이 이 중 하나일 때만 보이기. 예: {"format": ["mp3", "m4a"]} */
  when?: Record<string, string[]>;
  /** 글자를 가려서 받기(암호) */
  secret?: boolean;
  /** 화면에 그리지 않는 옵션(도구 전용 화면이 채움) */
  hidden?: boolean;
  /** 글자 칸: 입력되지 않게 뺄 글자. 예: "\"" */
  strip?: string;
  /** 글자 칸: 이 조건일 때 영문·숫자·공백·기호(ASCII)만 입력되게. 예: {"format": ["zip"]} */
  ascii_when?: Record<string, string[]>;
  /** 도구 전용 화면에서 묶어 보여 줄 칸(예: 영상 편집의 screen·sound) */
  section?: string;
  /** 영상일 때만 보이기(음원이면 숨김) */
  video_only?: boolean;
}

export interface Manifest {
  /** 실행 버튼 글자(없으면 '실행') */
  run_label?: string;
  /** 파일을 넣기 전 단계의 제목(도구 전용 준비 화면이 있을 때) */
  prepare_label?: string;
  /** 옵션 단계 제목(없으면 '옵션 고르기') */
  options_label?: string;
  id: string;
  name: string;
  description: string;
  category: string;
  inputs: string[];
  multi: boolean;
  batch: "each" | "all";
  engines: string[];
  tier: number;
  order: number;
  keywords: string[];
  options: OptionDef[];
  /** 파일 대신 링크를 넣는 도구(다운로드) */
  link?: boolean;
  /** 끝났을 때 결과 아래에 보여 줄 한 줄 */
  result_note?: string;
  /** 파일 없이도 실행할 수 있음 */
  inputs_optional?: boolean;
  /** 실행 버튼 없이 화면에서 바로 보여 주는 도구 */
  instant?: boolean;
}

export interface Category {
  id: string;
  name: string;
  icon: string;
}

export type JobState = "queued" | "running" | "done" | "failed" | "canceled";

export interface Job {
  id: string;
  tool_id: string;
  tool_name: string;
  inputs: string[];
  options: Record<string, unknown>;
  batch: string;
  state: JobState;
  progress: number;
  eta: number | null;
  message: { code: string; params: Record<string, unknown> } | null;
  outputs: string[];
  error: { code: string; detail: string; params: Record<string, unknown> } | null;
  note?: { code: string; params: Record<string, unknown> } | null;
  created: number;
  started: number | null;
  finished: number | null;
}

export interface FileInfo {
  path: string;
  name: string;
  size: number | null;
  mime: string;
  is_dir: boolean;
}

export type ThemeMode = "light" | "dark" | "system";

export interface Settings {
  theme: ThemeMode;
  /** 색 테마 id(themes/palettes.json) */
  palette: string;
  /** 글꼴 조합 id(themes/fonts.json) */
  font: string;
  /** "theme" = 색 테마의 원래 강조색, 아니면 accents.json 의 id */
  accent: string;
  character: boolean;
  motion: boolean;
  sound: boolean;
  output_mode: "beside" | "folder";
  output_folder: string;
  /** 영상·음원 다운로드 저장 폴더(비면 다운로드 폴더) */
  download_folder: string;
  favorites: string[];
  recents: string[];
  notices_seen: string[];
  capture_hotkey: boolean;
  /** 캐릭터를 누른(쓰다듬은) 횟수 */
  pet_count: number;
}

export interface ThemeFile {
  name: string;
  color: Record<string, string>;
  font: Record<string, string>;
  shape: Record<string, string>;
}

export interface AccentDef {
  label: string;
  light: Record<string, string>;
  dark: Record<string, string>;
}

export interface PaletteMode {
  color: Record<string, string>;
  /** "theme" + 공용 강조색마다 accent·onAccent·accentText·accentSoft */
  accents: Record<string, Record<string, string>>;
}

export interface Palette {
  id: string;
  label: string;
  desc: string;
  /** Darkroom 원래 밝기(다른 밝기 판은 같은 색 계열로 만든 것) */
  native: "light" | "dark" | "both";
  light: PaletteMode;
  dark: PaletteMode;
}

export interface FontPack {
  id: string;
  label: string;
  desc: string;
  /** 본문 */
  family: string;
  /** 큰 숫자(계산기·미리보기 숫자) */
  num: string;
  /** 경로·코드(고정폭) */
  mono: string;
}

export interface Themes {
  light: ThemeFile;
  dark: ThemeFile;
  accents: Record<string, AccentDef>;
  palettes: Palette[];
  fonts: FontPack[];
}

export interface CharacterImage {
  src: string;
  src2x?: string;
}

export type CharacterName = "face" | "hello" | "idle" | "working" | "done" | "fail";

export interface MediaInfo {
  duration: number;
  has_video: boolean;
  has_audio: boolean;
  width: number | null;
  height: number | null;
  fps: number | null;
  vcodec: string | null;
  acodec: string | null;
  sample_rate: number | null;
  channels: number | null;
}

export interface RenameStep {
  old: string;
  new: string;
  changed: boolean;
}

export interface CaptureHistoryItem {
  id: string;
  thumb: string;
  created: number;
  width: number;
  height: number;
  /** 저장된 표시 개수 */
  marks: number;
}

export interface CaptureHistory {
  items: CaptureHistoryItem[];
  total: number;
  page: number;
  pages: number;
  per_page: number;
  keep: { max: number; days: number };
}

export interface CaptureShot {
  /** 지난 캡처 기록의 번호(표시를 저장하는 곳) */
  id?: string;
  path: string;
  url: string;
  width: number;
  height: number;
}

export interface TtsVoice {
  name: string;
  lang: string;
}

export interface VoiceModelInfo {
  name: string;
  path: string;
  size_mb: number;
  has_index: boolean;
}

export interface RecordPrepare {
  encoder: { id: string; name: string; gpu: boolean };
  mics: { id: string; name: string }[];
  windows: { hwnd: number; title: string }[];
  recording: boolean;
}

export interface UninstallProgram {
  id: string;
  name: string;
  version: string;
  publisher: string;
  location: string;
  size_kb: number;
  date: string;
  scope: "machine" | "user";
  problems: string[];
  protected: string;
}

export interface UninstallItem {
  id: string;
  kind: "uninstall_key" | "folder" | "shortcut" | "data_folder" | "settings_key";
  target: string;
  /** 보여 줄 위치(레지스트리는 HKEY_... 전체 경로) */
  display: string;
  default: boolean;
  admin: boolean;
  size: number;
}

export interface UninstallResult {
  results?: (UninstallItem & { outcome: string })[];
  backup?: string;
  error?: string;
}

/** [글자, 바뀜?] */
export type DiffSegment = [string, boolean];

export interface DiffTextRow {
  t: "same" | "change" | "add" | "del" | "skip" | "more";
  a?: number;
  b?: number;
  text?: string;
  sa?: DiffSegment[];
  sb?: DiffSegment[];
  count?: number;
}

export interface DiffCellChange {
  t: "cell" | "row_added" | "row_removed";
  at: string;
  was?: string | null;
  a?: string;
  b?: string;
}

/** 나란히 보는 엑셀 비교의 한 줄. same 은 c(두 쪽 같음), change 는 ca·cb 와 바뀐 칸 번호 d(0부터). */
export interface DiffGridRow {
  t: "same" | "change" | "add" | "del" | "skip" | "more";
  a?: number;
  b?: number;
  c?: string[];
  ca?: string[];
  cb?: string[];
  d?: number[];
  count?: number;
}

export interface DiffSheet {
  name: string;
  status: "same" | "changed" | "added" | "removed";
  changes: DiffCellChange[];
  more: number;
  count?: number;
  cols?: number;
  cols_cut?: boolean;
  folded?: boolean;
  grid?: DiffGridRow[];
}

export interface DiffResult {
  kind?: "text" | "excel";
  same?: boolean;
  names?: string[];
  rows?: DiffTextRow[];
  stats?: { added: number; removed: number; changed: number };
  sheets?: DiffSheet[];
  total?: number;
  error?: string;
  params?: Record<string, unknown>;
}

export interface EncodingPreview {
  encoding?: string;
  repaired?: boolean;
  lines?: string[];
  error?: string;
}

export interface SubtitleCue {
  start: number;
  end: number;
  text: string;
}

export interface ModelInfo {
  id: string;
  name: string;
  installed: boolean;
  size_mb: number;
}

export interface MissingEngine {
  id: string;
  name: string;
  size_mb: number;
}

export interface UpdateResult {
  ok: boolean;
  code?: string;
  detail?: string;
  updated: { id: string; from: string | null; to: string }[];
  current: { id: string; version: string | null }[];
}

export interface DownloadInfo {
  url?: string;
  error?: string;
  update_retry?: boolean;
  detail?: string;
  kind?: "video" | "playlist";
  title?: string;
  channel?: string;
  duration?: number | null;
  thumbnail?: string | null;
  heights?: number[];
  count?: number;
  entries?: { title: string; duration: number | null }[];
  in_playlist?: boolean;
  /** 실시간 방송(지금부터 녹화) */
  live?: boolean;
  /** 아직 시작 안 한 방송 */
  upcoming?: boolean;
}

export interface EngineInfo {
  id: string;
  name: string;
  version: string | null;
  bundled: boolean;
}

export interface Bootstrap {
  app: { name: string; version: string; maker: { name: string; mark: string | null } };
  categories: Category[];
  tools: Manifest[];
  tool_errors: string[];
  settings: Settings;
  themes: Themes;
  characters: Record<CharacterName, CharacterImage | null>;
  jobs: Job[];
  system: { dark: boolean };
  /** 탐색기 오른쪽 클릭 메뉴로 켤 때 넘어온 파일 */
  open?: string[];
}

/** 사용 설명서(app/core/guide.py 가 guide/guide.md 를 나눈 것). 글은 모두 파일에서 온다 */
export interface GuideSpan {
  t: string;
  b?: boolean;
  k?: boolean;
}
export type GuideBlock =
  | { type: "p"; spans: GuideSpan[] }
  | { type: "steps" | "list"; items: GuideSpan[][] }
  | { type: "tip"; label: string; spans: GuideSpan[] };
export interface GuideItem {
  title: string;
  images: string[];
  caption: string;
  tool: string | null;
  blocks: GuideBlock[];
}
export interface GuideSection {
  id: string;
  name: string;
  subtitle: string;
  blocks: GuideBlock[];
  items: GuideItem[];
}
export interface Guide {
  title: string;
  intro: GuideBlock[];
  sections: GuideSection[];
  footer: GuideBlock[];
  problems: { code: "image_missing" | "tool_missing"; name: string; line: number }[];
}

/** app/api.py 의 Api 클래스와 같은 모양 */
export interface Api {
  bootstrap(): Promise<Bootstrap>;
  system_theme(): Promise<{ dark: boolean }>;
  /** 창 맨 위 제목 줄 색(윈도우 11). 색은 테마 토큰 값 */
  set_titlebar(colors: { caption: string; text: string; border: string; dark: boolean }): Promise<boolean>;
  set_settings(patch: Partial<Settings>): Promise<Settings>;
  toggle_favorite(toolId: string): Promise<Settings>;
  mark_notice(id: string): Promise<Settings>;
  download_folder(): Promise<string>;
  describe_files(paths: string[]): Promise<FileInfo[]>;
  recommend(paths: string[]): Promise<string[]>;
  filter_inputs(toolId: string, paths: string[]): Promise<string[]>;
  pick_files(toolId: string | null): Promise<string[]>;
  pick_folder(): Promise<string | null>;
  open_folder(path: string): Promise<boolean>;
  open_file(path: string): Promise<boolean>;
  run_tool(toolId: string, inputs: string[], options: Record<string, unknown>): Promise<Job[]>;
  cancel_job(id: string): Promise<void>;
  list_jobs(): Promise<Job[]>;
  clear_finished(): Promise<void>;
  media_info(path: string): Promise<MediaInfo | null>;
  media_url(path: string): Promise<string | null>;
  media_timeline(path: string): Promise<{ thumbs: string | null; peaks: number[] }>;
  engine_status(): Promise<EngineInfo[]>;
  update_engines(): Promise<UpdateResult>;
  download_info(text: string): Promise<DownloadInfo>;
  live_stop(jobId: string): Promise<boolean>;
  missing_engines(toolId: string, options: Record<string, unknown>): Promise<MissingEngine[]>;
  install_engines(toolId: string, options: Record<string, unknown>): Promise<{ started: boolean }>;
  pdf_thumbnails(path: string): Promise<{ count: number; pages: string[]; error?: string }>;
  hwp_mode(): Promise<{ mode: "hancom" | "basic" }>;
  doc_preview(path: string): Promise<string | null>;
  pdf_page_image(path: string, which: string | number): Promise<{ src: string; width: number; height: number; index: number; count: number } | null>;
  pick_stamp(removeWhite: boolean): Promise<string | null>;
  signatures(): Promise<{ id: string; image: string }[]>;
  signature_save(image: string): Promise<{ id?: string; error?: string }>;
  signature_export(image: string): Promise<{ path?: string; error?: string }>;
  signature_delete(id: string): Promise<boolean>;
  make_seal(text: string, shape: string): Promise<{ image?: string; error?: string }>;
  models_status(): Promise<ModelInfo[]>;
  read_srt(path: string): Promise<SubtitleCue[] | null>;
  encoding_preview(path: string): Promise<EncodingPreview>;
  diff_preview(paths: string[], options: Record<string, unknown>): Promise<DiffResult>;
  uninstall_list(): Promise<UninstallProgram[]>;
  record_prepare(): Promise<RecordPrepare>;
  tts_voices(): Promise<TtsVoice[]>;
  voice_models(): Promise<VoiceModelInfo[]>;
  voice_model_add(): Promise<{ name?: string; error?: string; has_index?: boolean; index_added?: boolean; index_error?: string }>;
  voice_model_remove(name: string): Promise<VoiceModelInfo[]>;
  tts_preview(options: Record<string, unknown>): Promise<{ url?: string; error?: string }>;
  record_pick_region(): Promise<{ x: number; y: number; w: number; h: number } | null>;
  record_pick_window(): Promise<{ hwnd: number; w: number; h: number } | null>;
  record_stop(): Promise<boolean>;
  mic_devices(): Promise<{ id: string; name: string }[]>;
  mic_pause(): Promise<boolean>;
  mic_stop(): Promise<boolean>;
  record_start(): Promise<boolean>;
  clipboard_status(): Promise<{ image: boolean; files: boolean }>;
  clipboard_inputs(): Promise<string[]>;
  capture_from_clipboard(): Promise<CaptureShot | null>;
  record_review(jobId: string, action: "save" | "again" | "discard", start: number, end: number): Promise<boolean>;
  uninstall_scan(id: string): Promise<{ program?: UninstallProgram; items?: UninstallItem[]; error?: string }>;
  uninstall_run(id: string): Promise<string>;
  uninstall_execute(id: string, chosen: string[]): Promise<UninstallResult>;
  save_srt(path: string, cues: SubtitleCue[]): Promise<boolean>;
  qr_preview(options: Record<string, unknown>): Promise<string | null>;
  qr_read(path: string): Promise<string[]>;
  read_text(path: string): Promise<string | null>;
  open_maker_page(): Promise<boolean>;
  guide(): Promise<Guide | null>;
  guide_image(name: string): Promise<string | null>;
  guide_document(): Promise<string | null>;
  speaker_names(path: string): Promise<string[]>;
  rename_speakers(path: string, names: Record<string, string>): Promise<boolean>;
  spell_check(text: string): Promise<{ text?: string; changes?: SpellChange[]; error?: string }>;
  spell_cancel(): Promise<void>;
  spell_save(text: string, source: string | null): Promise<{ path: string }>;
  organize_preview(folder: string, options: Record<string, unknown>): Promise<{ total: number; folders: { folder: string; count: number }[]; root: string }>;
  organize_undo(): Promise<{ ok: boolean; restored: number; skipped: number }>;
  delete_model(id: string): Promise<ModelInfo[]>;
  capture(kind: string, hwnd?: number | null, monitor?: number): Promise<CaptureShot | null>;
  capture_monitors(): Promise<{ index: number; left: number; top: number; width: number; height: number; primary: boolean; name: string }[]>;
  capture_history(page: number, perPage?: number): Promise<CaptureHistory>;
  capture_open(
    id: string,
  ): Promise<(CaptureShot & { id: string; marks: unknown[]; redo?: unknown[]; past?: unknown[][]; future?: unknown[][] }) | null>;
  capture_save_marks(id: string, data: { marks: unknown[]; past: unknown[][]; future: unknown[][] }): Promise<boolean>;
  capture_delete(id: string): Promise<boolean>;
  capture_clear(): Promise<number>;
  capture_windows(): Promise<{ hwnd: number; title: string }[]>;
  image_preview(toolId: string, path: string, options: Record<string, unknown>): Promise<{ src: string; width: number; height: number } | null>;
  rename_preview(paths: string[], options: Record<string, unknown>): Promise<RenameStep[]>;
  rename_undo(): Promise<{ ok: boolean; restored: number; skipped: number; code?: string }>;
  rename_last(): Promise<{ time: number; count: number } | null>;
  clipboard_url(): Promise<string | null>;
}

/** 맞춤법 교정에서 바뀐 곳(원문 위치 start~end, 어절 단위) */
export interface SpellChange {
  start: number;
  end: number;
  before: string;
  after: string;
  kind: "space" | "spell";
}

export type BackendEvent =
  | { kind: "job"; payload: Job }
  | { kind: "jobs"; payload: Job[] }
  | { kind: "settings"; payload: Settings }
  | { kind: "drop"; payload: { paths: string[] } }
  | { kind: "engines"; payload: EngineInfo[] }
  | { kind: "engine_update"; payload: { engine: string; got: number; total: number } }
  | { kind: "engine_install"; payload: { engine: string; got: number; total: number } }
  | { kind: "engine_install_done"; payload: { tool_id: string; ok: boolean; code?: string } }
  | { kind: "capture"; payload: CaptureShot }
  | { kind: "hotkey"; payload: { ok: boolean } }
  | { kind: "spell_progress"; payload: { done: number; total: number } };
