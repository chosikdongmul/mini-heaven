// QR코드: 만들기는 미리보기를 바로 보여 주고, 읽기는 넣은 사진마다 읽은 글을 바로 보여 준다(복사 가능).
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import { toast } from "../../store";
import type { ToolOptionsProps } from "../index";

export function QrOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const mode = String(values.mode ?? "make");
  const [preview, setPreview] = useState<string | null>(null);
  const [read, setRead] = useState<Record<string, string[]>>({});
  const makeKey = JSON.stringify([values.text, values.color, values.logo]);
  const readKey = inputs.map((f) => f.path).join("|");

  useEffect(() => {
    if (mode !== "make") return;
    let alive = true;
    const timer = window.setTimeout(async () => {
      const url = await (await getApi()).qr_preview(values);
      if (alive) setPreview(url);
    }, 200);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // 담을 글·색·로고가 바뀔 때만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, makeKey]);

  useEffect(() => {
    if (mode !== "read") return;
    let alive = true;
    void (async () => {
      const api = await getApi();
      const result: Record<string, string[]> = {};
      for (const f of inputs) result[f.path] = await api.qr_read(f.path);
      if (alive) setRead(result);
    })();
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, readKey]);

  return (
    <div className="qr">
      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />
      {mode === "make" && (
        <>
          <div className="row logo-row">
            <button
              className="btn small"
              onClick={async () => {
                const png = await (await getApi()).pick_stamp(false);
                if (png) onChange("logo", png);
              }}
              disabled={disabled}
            >
              <Icon name="image" size={16} />
              {values.logo ? t("watermark.changeLogo") : t("qr.addLogo")}
            </button>
            {Boolean(values.logo) && (
              <button className="btn ghost small" onClick={() => onChange("logo", "")} disabled={disabled}>
                {t("watermark.removeLogo")}
              </button>
            )}
          </div>
          {preview ? (
            <img className="qr-preview" src={preview} alt="" data-testid="qr-preview" />
          ) : (
            <p className="muted small-hint">{t("qr.needText")}</p>
          )}
        </>
      )}
      {mode === "read" && (
        <div className="qr-read" data-testid="qr-read">
          {inputs.length === 0 && <p className="muted small-hint">{t("qr.dropImage")}</p>}
          {inputs.map((f) => (
            <div key={f.path} className="qr-read-row">
              <span className="muted">{f.name}</span>
              {(read[f.path] ?? []).length === 0 ? (
                <span className="muted">{read[f.path] ? t("qr.notFound") : "…"}</span>
              ) : (
                read[f.path].map((text, i) => (
                  <div key={i} className="row">
                    <code className="path qr-text">{text}</code>
                    <button
                      className="btn small"
                      onClick={async () => {
                        await navigator.clipboard.writeText(text);
                        toast(t("qr.copied"));
                      }}
                    >
                      {t("qr.copy")}
                    </button>
                  </div>
                ))
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
