import { useEffect, useState } from "react";
import { t } from "../i18n";
import { resolveMode, applyTheme, titlebarColors } from "../theme/applyTheme";
import { getApi } from "../bridge";
import { setState, useStore } from "../store";
import { Character } from "../characters/Character";
import { GuideView } from "./GuideView";
import { Home } from "./Home";
import { JobTray } from "./JobTray";
import { SettingsView } from "./SettingsView";
import { Sidebar } from "./Sidebar";
import { ToolView } from "./ToolView";
import { usePasteShortcut } from "./usePaste";

function useTheme() {
  const boot = useStore((s) => s.boot);
  const settings = useStore((s) => s.settings);
  const systemDark = useStore((s) => s.systemDark);

  // 윈도우 밝기 설정이 바뀌면 바로 따라간다
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setState({ systemDark: mq.matches });
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (!boot || !settings) return;
    applyTheme(boot.themes, settings, systemDark);
    setState({ mode: resolveMode(settings, systemDark) });
    const bar = titlebarColors(boot.themes, settings, systemDark);
    void getApi().then((api) => api.set_titlebar(bar));
  }, [boot, settings, systemDark]);
}

function useDragOverlay(): boolean {
  const [dragging, setDragging] = useState(false);
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: DragEvent) => !!e.dataTransfer && Array.from(e.dataTransfer.types).includes("Files");
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth++;
      setDragging(true);
    };
    const leave = () => {
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDragging(false);
    };
    const over = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      e.preventDefault();
      depth = 0;
      setDragging(false);
      // 실제 앱은 파이썬 쪽이 전체 경로를 'drop' 이벤트로 보내 준다.
      // 브라우저 개발 화면(가짜 백엔드)에서는 경로를 알 수 없어 파일 이름으로 흉내 낸다.
      if (import.meta.env.DEV && !window.pywebview && e.dataTransfer) {
        const paths = Array.from(e.dataTransfer.files).map((f) => `C:\\dev\\${f.name}`);
        window.dispatchEvent(new CustomEvent("mh", { detail: { kind: "drop", payload: { paths } } }));
      }
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, []);
  return dragging;
}

export function App() {
  const boot = useStore((s) => s.boot);
  const bootError = useStore((s) => s.bootError);
  const route = useStore((s) => s.route);
  const toasts = useStore((s) => s.toasts);
  useTheme();
  usePasteShortcut(); // Ctrl+V: 클립보드의 그림·파일 넣기
  const dragging = useDragOverlay();

  if (!boot) {
    return <div className="loading">{bootError ? t("app.backendUnavailable") : t("app.loading")}</div>;
  }

  const tool = route.name === "tool" ? boot.tools.find((x) => x.id === route.id) : undefined;

  return (
    <div className="app">
      <Sidebar />
      <main id="main" className="main">
        {route.name === "settings" ? <SettingsView /> : route.name === "guide" ? <GuideView /> : tool ? <ToolView key={tool.id} tool={tool} /> : <Home />}
      </main>
      <JobTray />
      <div className="toasts" aria-live="polite">
        {toasts.map((x) => (
          <div key={x.id} className="toast">{x.text}</div>
        ))}
      </div>
      {dragging && (
        <div className="drop-overlay" aria-hidden="true">
          <div className="drop-overlay-card">
            <Character name="idle" size={72} />
            <span>{tool ? t("tool.dropHere") : t("home.dropHint")}</span>
          </div>
        </div>
      )}
    </div>
  );
}
