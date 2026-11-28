// 인코딩 고치기: 넣은 파일을 어떤 형식으로 읽었는지와, 고친 뒤 앞부분을 미리 보여 준다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t, tDynamic } from "../../i18n";
import { OptionsForm } from "../../shell/OptionsForm";
import type { EncodingPreview } from "../../types";
import type { ToolOptionsProps } from "../index";

export function TextEncodingOptions(props: ToolOptionsProps) {
  const file = props.inputs[0];
  const [preview, setPreview] = useState<EncodingPreview | null>(null);

  useEffect(() => {
    setPreview(null);
    if (!file) return;
    let alive = true;
    void getApi()
      .then((api) => api.encoding_preview(file.path))
      .then((p) => alive && setPreview(p));
    return () => {
      alive = false;
    };
  }, [file]);

  return (
    <>
      <OptionsForm options={props.tool.options} values={props.values} onChange={props.onChange} disabled={props.disabled} />
      {file && preview && (
        <div className="encoding-preview" data-testid="encoding-preview">
          {preview.error ? (
            <p className="error-text">{tDynamic(`error.${preview.error}.title`, { name: file.name }, "error.unexpected.title")}</p>
          ) : (
            <>
              <p className="muted">
                {t("encoding.detected", { name: file.name, encoding: preview.encoding ?? "" })}
                {preview.repaired && <strong className="encoding-repaired"> {t("encoding.repaired")}</strong>}
              </p>
              <pre className="encoding-lines" data-testid="encoding-lines">
                {(preview.lines ?? []).join("\n")}
              </pre>
            </>
          )}
        </div>
      )}
    </>
  );
}
