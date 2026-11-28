// 사진 날짜별 정리: 옵션을 바꿀 때마다 어떤 폴더로 몇 장씩 나뉠지 먼저 보여 준다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import { toast } from "../../store";
import type { Job } from "../../types";
import type { ToolOptionsProps } from "../index";

interface Preview {
  total: number;
  folders: { folder: string; count: number }[];
  root: string;
}

export function OrganizeOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const folder = inputs[0];
  const [preview, setPreview] = useState<Preview | null>(null);
  const key = JSON.stringify([folder?.path, values]);

  useEffect(() => {
    if (!folder) return;
    let alive = true;
    const timer = window.setTimeout(async () => {
      const p = await (await getApi()).organize_preview(folder.path, values);
      if (alive) setPreview(p);
    }, 200);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // 폴더와 옵션 내용으로 다시 계산
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return (
    <>
      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />
      {folder && preview && (
        <div className="rename-preview" data-testid="organize-preview">
          <p className="muted">
            {preview.total ? t("organize.willSort", { count: preview.total, root: preview.root }) : t("organize.none")}
          </p>
          {preview.total > 0 && (
            <ul>
              {preview.folders.map((f) => (
                <li key={f.folder} className="changed">
                  <span className="new">
                    <Icon name="folder" size={16} /> {f.folder}
                  </span>
                  <span />
                  <span className="old">{t("organize.count", { count: f.count })}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

export function OrganizeResult({ jobs }: { jobs: Job[] }) {
  const job = jobs.find((j) => j.state === "done");
  const [undone, setUndone] = useState(false);
  if (!job || job.options.action !== "move") return null;
  return (
    <div className="row rename-undo">
      {undone ? (
        <span className="muted">{t("organize.undone")}</span>
      ) : (
        <button
          className="btn"
          onClick={async () => {
            const result = await (await getApi()).organize_undo();
            if (result.ok) {
              setUndone(true);
              toast(t("organize.undoDone", { count: result.restored }));
            }
          }}
          data-testid="organize-undo"
        >
          <Icon name="refresh" size={18} />
          {t("rename.undo")}
        </button>
      )}
    </div>
  );
}
