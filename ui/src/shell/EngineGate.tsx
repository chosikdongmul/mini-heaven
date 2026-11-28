// 처음 쓸 때 받아야 하는 엔진(LibreOffice, Java 등)이 있으면 도구 화면 위에 알려 주고 받게 한다.
import { useEffect, useState } from "react";
import { getApi, onBackendEvent } from "../bridge";
import { t, tDynamic } from "../i18n";
import type { MissingEngine } from "../types";
import { Icon } from "./Icon";

interface Props {
  toolId: string;
  options: Record<string, unknown>;
  onReady: (ready: boolean) => void;
}

export function EngineGate({ toolId, options, onReady }: Props) {
  const [missing, setMissing] = useState<MissingEngine[] | null>(null);
  const [installing, setInstalling] = useState(false);
  const [progress, setProgress] = useState<Record<string, number>>({});
  const [error, setError] = useState<string | null>(null);
  const [check, setCheck] = useState(0);
  const optionKey = JSON.stringify(options);

  useEffect(() => {
    let alive = true;
    void getApi()
      .then((api) => api.missing_engines(toolId, options))
      .then((list) => {
        if (!alive) return;
        setMissing(list);
        onReady(list.length === 0);
      });
    return () => {
      alive = false;
    };
    // options 는 내용으로 비교한다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [toolId, optionKey, check]);

  useEffect(
    () =>
      onBackendEvent((event) => {
        if (event.kind === "engine_install") {
          const { engine, got, total } = event.payload;
          setProgress((p) => ({ ...p, [engine]: total ? got / total : 0 }));
        } else if (event.kind === "engine_install_done" && event.payload.tool_id === toolId) {
          setInstalling(false);
          if (!event.payload.ok) setError(event.payload.code ?? "failed");
          setCheck((n) => n + 1);
        }
      }),
    [toolId],
  );

  if (!missing || missing.length === 0) return null;
  const total = missing.reduce((sum, m) => sum + m.size_mb, 0);

  return (
    <section className="panel engine-gate" data-testid="engine-gate">
      <div className="engine-gate-head">
        <Icon name="download" size={22} />
        <div>
          <h2>{t("engines.needTitle")}</h2>
          <p className="muted">{t("engines.needBody", { size: total })}</p>
        </div>
      </div>
      <ul className="engine-list">
        {missing.map((m) => (
          <li key={m.id}>
            <span className="engine-name">{m.name}</span>
            <span className="muted">{t("engines.size", { size: m.size_mb })}</span>
            {installing && (
              <span className="progress engine-progress" role="progressbar" aria-valuenow={Math.round((progress[m.id] ?? 0) * 100)} aria-label={m.name}>
                <span style={{ width: `${Math.round((progress[m.id] ?? 0) * 100)}%` }} />
              </span>
            )}
          </li>
        ))}
      </ul>
      {error && <p className="error-text">{tDynamic(`update.error.${error}`, {}, "update.error.failed")}</p>}
      <div className="row">
        <button
          className="btn primary"
          disabled={installing}
          onClick={async () => {
            setError(null);
            setInstalling(true);
            setProgress({});
            await (await getApi()).install_engines(toolId, options);
          }}
          data-testid="engine-install"
        >
          {installing ? t("engines.installing") : t("engines.install")}
        </button>
        <span className="muted">{t("engines.installHelp")}</span>
      </div>
    </section>
  );
}
