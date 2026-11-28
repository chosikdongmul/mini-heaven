import { t, tDynamic } from "../i18n";
import { fileName, formatDuration } from "../lib/format";
import { cancelJob } from "../store";
import { getApi } from "../bridge";
import type { Job } from "../types";
import { Icon } from "./Icon";

export const isActive = (j: Job) => j.state === "queued" || j.state === "running";

export function jobLabel(job: Job): string {
  return job.inputs.length === 1 ? fileName(job.inputs[0]) : job.inputs.map(fileName).join(", ") || job.tool_name;
}

export function JobRow({ job, showTool = false }: { job: Job; showTool?: boolean }) {
  const percent = Math.round(job.progress * 100);
  let status: string = t(`job.${job.state}`);
  if (job.state === "running") {
    status = job.message ? tDynamic(`message.${job.message.code}`, job.message.params) : `${percent}%`;
    if (job.eta !== null && !job.message) status += ` · ${t("job.eta", { time: formatDuration(job.eta) })}`;
  }
  return (
    <div className={`job-row state-${job.state}`} data-testid={`job-${job.id}`} data-state={job.state}>
      <div className="job-main">
        <div className="job-title">
          {showTool && <span className="job-tool">{job.tool_name}</span>}
          <span className="job-name" title={job.inputs.join("\n")}>{jobLabel(job)}</span>
        </div>
        {isActive(job) && (
          <div
            className="progress"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            aria-label={jobLabel(job)}
          >
            <span style={{ width: `${percent}%` }} />
          </div>
        )}
        <div className="job-status">
          <span className={`status-text ${job.state}`}>{status}</span>
          {job.state === "running" && <span className="muted">{percent}%</span>}
          {job.state === "failed" && job.error && (
            <span className="muted">{tDynamic(`error.${job.error.code}.title`, job.error.params, "error.unexpected.title")}</span>
          )}
        </div>
      </div>
      {isActive(job) ? (
        <button className="btn small ghost" onClick={() => void cancelJob(job.id)} data-testid="job-cancel">
          {t("job.cancel")}
        </button>
      ) : job.state === "done" && job.outputs.length ? (
        <button
          className="icon-btn"
          onClick={async () => void (await getApi()).open_folder(job.outputs[0])}
          title={t("tool.openFolder")}
          aria-label={t("tool.openFolder")}
        >
          <Icon name="folder" size={18} />
        </button>
      ) : null}
    </div>
  );
}
