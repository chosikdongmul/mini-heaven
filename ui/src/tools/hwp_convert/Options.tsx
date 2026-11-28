// 한글 변환: 어떤 방식으로 바꾸는지(고품질/기본 모드)를 먼저 보여 준다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";

export function useHwpMode(): "hancom" | "basic" | null {
  const [mode, setMode] = useState<"hancom" | "basic" | null>(null);
  useEffect(() => {
    void getApi()
      .then((api) => api.hwp_mode())
      .then((r) => setMode(r.mode));
  }, []);
  return mode;
}

export function HwpOptions(props: ToolOptionsProps) {
  const mode = useHwpMode();
  return (
    <>
      {mode && (
        <div className={`mode-badge ${mode}`} data-testid="hwp-mode" data-mode={mode}>
          <Icon name={mode === "hancom" ? "check" : "alert"} size={18} />
          <div>
            <strong>{t(`hwp.mode.${mode}`)}</strong>
            <span className="muted">{t(`hwp.mode.${mode}Help`)}</span>
          </div>
        </div>
      )}
      <OptionsForm options={props.tool.options} values={props.values} onChange={props.onChange} disabled={props.disabled} />
    </>
  );
}
