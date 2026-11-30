// 클립보드에서 넣기: 어디서든 Ctrl+V(글자 칸이 아닐 때) → 도구 화면이면 그 도구에, 홈이면 끌어다 놓기처럼 추천,
// 화면 캡처면 클립보드 그림을 바로 연다. 그리고 [클립보드에서 가져오기] 단추를 보일지 알려 주는 훅.
import { useEffect, useState } from "react";
import { getApi } from "../bridge";
import { pasteFromClipboard } from "../store";

const editable = (el: EventTarget | null) => {
  const node = el as HTMLElement | null;
  if (!node) return false;
  const tag = node.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || node.isContentEditable;
};

export function usePasteShortcut(): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "v") || editable(e.target)) return;
      e.preventDefault();
      void pasteFromClipboard();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/** 지금 클립보드에 그림·파일이 있는지. 창으로 돌아올 때와 몇 초마다 다시 본다(내용은 읽지 않아 가볍다) */
export function useClipboardStatus(): { image: boolean; files: boolean } {
  const [status, setStatus] = useState({ image: false, files: false });
  useEffect(() => {
    let alive = true;
    const check = () =>
      void getApi()
        .then((api) => api.clipboard_status())
        .then((s) => alive && setStatus((old) => (old.image === s.image && old.files === s.files ? old : s)))
        .catch(() => undefined);
    check();
    const timer = window.setInterval(() => document.visibilityState === "visible" && check(), 2500);
    window.addEventListener("focus", check);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, []);
  return status;
}
