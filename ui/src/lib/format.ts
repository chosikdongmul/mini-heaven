import { t } from "../i18n";

export function formatSize(bytes: number | null): string {
  if (bytes === null) return "";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i++;
  }
  return `${value >= 10 || i === 0 ? Math.round(value) : value.toFixed(1)} ${units[i]}`;
}

export function formatDuration(seconds: number): string {
  const s = Math.max(1, Math.round(seconds));
  if (s < 60) return t("job.seconds", { n: s });
  return t("job.minutes", { m: Math.floor(s / 60), s: s % 60 });
}

export function fileName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

/** 검색: 공백·대소문자 무시, 이름·키워드·설명에서 찾는다 */
export function normalize(text: string): string {
  return text.toLowerCase().replace(/\s+/g, "");
}

/** 재생 시간 표시: 1:05.3 / 1:02:05.3 */
export function formatClock(seconds: number): string {
  const s = Math.round(Math.max(0, seconds) * 10) / 10;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = (s % 60).toFixed(1).padStart(4, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** "1:05.3", "65.3", "1:02:05" 를 초로. 읽을 수 없으면 null */
export function parseClock(text: string): number | null {
  const parts = text.trim().replace(/,/g, ".").split(":");
  if (!parts.length || parts.length > 3 || parts.some((p) => p === "" || isNaN(Number(p)))) return null;
  return parts.reduce((acc, p) => acc * 60 + Number(p), 0);
}

/** 영상 길이: 9:57 / 1:02:05 */
export function formatLength(seconds: number): string {
  return formatClock(Math.round(seconds)).replace(/\.\d$/, "");
}
