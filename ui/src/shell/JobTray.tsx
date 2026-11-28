// 오른쪽 아래 작업 목록. 진행 중 개수를 배지로 보여 주고, 누르면 펼쳐진다.
import { useMemo } from "react";
import { getApi } from "../bridge";
import { t } from "../i18n";
import { setState, useStore } from "../store";
import { Icon } from "./Icon";
import { JobRow, isActive } from "./JobRow";

export function JobTray() {
  const jobsMap = useStore((s) => s.jobs);
  const open = useStore((s) => s.trayOpen);
  const jobs = useMemo(() => Object.values(jobsMap).sort((a, b) => b.created - a.created), [jobsMap]);
  const active = jobs.filter(isActive).length;
  const hasFinished = jobs.some((j) => !isActive(j));

  return (
    <div className="tray">
      {open && (
        <div className="tray-panel" role="dialog" aria-label={t("tray.title")} data-testid="tray-panel">
          <div className="section-head">
            <h2>{t("tray.title")}</h2>
            <button className="icon-btn" onClick={() => setState({ trayOpen: false })} aria-label={t("tray.close")}>
              <Icon name="close" size={18} />
            </button>
          </div>
          <div className="tray-list">
            {jobs.length === 0 && <p className="muted">{t("tray.empty")}</p>}
            {jobs.map((j) => <JobRow key={j.id} job={j} showTool />)}
          </div>
          {hasFinished && (
            <button className="btn ghost small" onClick={async () => void (await getApi()).clear_finished()}>
              {t("tray.clear")}
            </button>
          )}
        </div>
      )}
      <button
        className={`tray-button ${active ? "busy" : ""}`}
        onClick={() => setState({ trayOpen: !open })}
        aria-label={t("tray.toggle")}
        aria-expanded={open}
        title={t("tray.title")}
        data-testid="tray-button"
      >
        <Icon name="tray" size={22} />
        {active > 0 && <span className="badge" data-testid="tray-badge">{active}</span>}
      </button>
    </div>
  );
}
