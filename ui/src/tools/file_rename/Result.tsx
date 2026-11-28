// 이름 변경 결과: 넣은 파일 목록을 새 이름으로 바꿔 두고, '되돌리기'로 원래 이름으로 돌린다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { setState, toast } from "../../store";
import type { Job } from "../../types";

async function setInputs(toolId: string, paths: string[]) {
  const infos = await (await getApi()).describe_files(paths);
  setState((s) => ({ toolInputs: { ...s.toolInputs, [toolId]: infos } }));
}

export function RenameResult({ jobs }: { jobs: Job[] }) {
  const job = jobs.find((j) => j.state === "done");
  const [undone, setUndone] = useState(false);

  useEffect(() => {
    if (job) void setInputs(job.tool_id, job.outputs);
  }, [job]);

  if (!job) return null;
  return (
    <div className="row rename-undo">
      {undone ? (
        <span className="muted" data-testid="undone">{t("rename.undone")}</span>
      ) : (
        <button
          className="btn"
          onClick={async () => {
            const result = await (await getApi()).rename_undo();
            if (result.ok) {
              setUndone(true);
              await setInputs(job.tool_id, job.inputs);
              toast(t("rename.undoDone", { count: result.restored }));
            } else {
              toast(t("rename.undoNothing"));
            }
          }}
          data-testid="rename-undo"
        >
          <Icon name="refresh" size={18} />
          {t("rename.undo")}
        </button>
      )}
    </div>
  );
}
