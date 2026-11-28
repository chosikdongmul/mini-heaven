// 이름 일괄 변경: 옵션을 바꿀 때마다 바뀔 이름을 바로 보여 준다(실행할 때와 같은 계산).
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { fileName } from "../../lib/format";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import type { RenameStep } from "../../types";
import type { ToolOptionsProps } from "../index";

export function RenameOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const [preview, setPreview] = useState<RenameStep[]>([]);
  const key = JSON.stringify([inputs.map((f) => f.path), values]);

  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(async () => {
      const steps = inputs.length ? await (await getApi()).rename_preview(inputs.map((f) => f.path), values) : [];
      if (alive) setPreview(steps);
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // 넣은 파일과 옵션의 내용으로 다시 계산
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const changed = preview.filter((s) => s.changed).length;
  return (
    <>
      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />
      {preview.length > 0 && (
        <div className="rename-preview" data-testid="rename-preview">
          <p className="muted">{changed ? t("rename.willChange", { count: changed }) : t("rename.noChange")}</p>
          <ul>
            {preview.map((s) => (
              <li key={s.old} className={s.changed ? "changed" : ""}>
                <span className="old">{fileName(s.old)}</span>
                <Icon name="arrowRight" size={16} />
                <span className="new">{fileName(s.new)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
