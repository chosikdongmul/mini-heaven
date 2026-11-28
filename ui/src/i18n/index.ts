import ko from "./ko.json";

export type MessageKey = keyof typeof ko;

const table: Record<string, string> = ko;

/** 문구 찾기. "{name}" 자리는 params 값으로 바꾼다. */
export function t(key: MessageKey, params: Record<string, unknown> = {}): string {
  return format(table[key] ?? key, params);
}

/** 백엔드가 보낸 코드(error.xxx.title 등)처럼 이름이 실행 중에 정해지는 문구. 없으면 fallback. */
export function tDynamic(key: string, params: Record<string, unknown> = {}, fallback?: MessageKey): string {
  const text = table[key] ?? (fallback ? table[fallback] : undefined);
  return text === undefined ? key : format(text, params);
}

function format(text: string, params: Record<string, unknown>): string {
  return text.replace(/\{(\w+)\}/g, (_, name: string) => (name in params ? String(params[name]) : `{${name}}`));
}
