// 화면 ↔ 파이썬 백엔드 연결.
// 실제 앱에서는 pywebview가 window.pywebview.api 를 넣어 준다.
// `npm run dev`를 브라우저로만 열었을 때(개발 중 화면 확인)는 src/dev/mock.ts 의 가짜 백엔드를 쓴다.
import type { Api, BackendEvent } from "./types";

declare global {
  interface Window {
    pywebview?: { api: Api };
  }
}

let apiPromise: Promise<Api> | null = null;

function waitForPywebview(timeoutMs: number): Promise<Api | null> {
  return new Promise((resolve) => {
    if (window.pywebview?.api?.bootstrap) return resolve(window.pywebview.api);
    const timer = window.setTimeout(() => resolve(null), timeoutMs);
    window.addEventListener(
      "pywebviewready",
      () => {
        window.clearTimeout(timer);
        resolve(window.pywebview!.api);
      },
      { once: true },
    );
  });
}

export function getApi(): Promise<Api> {
  if (!apiPromise) {
    apiPromise = (async () => {
      const real = await waitForPywebview(import.meta.env.DEV ? 1500 : 60_000);
      if (real) return real;
      if (import.meta.env.DEV) {
        const { createMockApi } = await import("./dev/mock");
        return createMockApi();
      }
      throw new Error("backend_unavailable");
    })();
  }
  return apiPromise;
}

export function onBackendEvent(handler: (event: BackendEvent) => void): () => void {
  const listener = (e: Event) => handler((e as CustomEvent).detail as BackendEvent);
  window.addEventListener("mh", listener);
  return () => window.removeEventListener("mh", listener);
}
