// 워터마크·모자이크: 옵션을 바꿀 때마다 결과를 미리 보여 준다. 모자이크는 미리보기 위에 끌어서 가릴 곳을 그린다.
import { useEffect, useRef, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";

interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

const clamp = (v: number) => Math.min(1, Math.max(0, v));

export function WatermarkOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const file = inputs[0];
  const mode = String(values.mode ?? "watermark");
  const regions = (Array.isArray(values.regions) ? values.regions : []) as Rect[];
  const [preview, setPreview] = useState<string | null>(null);
  const [draft, setDraft] = useState<Rect | null>(null);
  const area = useRef<HTMLDivElement>(null);
  const start = useRef<{ x: number; y: number } | null>(null);
  const key = JSON.stringify([file?.path, values]);

  useEffect(() => {
    if (!file) return;
    let alive = true;
    const timer = window.setTimeout(async () => {
      const result = await (await getApi()).image_preview(tool.id, file.path, values);
      if (alive && result) setPreview(result.src);
    }, 250);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // 넣은 파일과 옵션 내용으로 다시 그린다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const at = (e: React.PointerEvent) => {
    const r = area.current!.getBoundingClientRect();
    return { x: clamp((e.clientX - r.left) / r.width), y: clamp((e.clientY - r.top) / r.height) };
  };

  return (
    <div className="watermark">
      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />
      {mode === "watermark" && (
        <div className="row logo-row">
          <button
            className="btn small"
            onClick={async () => {
              const png = await (await getApi()).pick_stamp(false);
              if (png) onChange("logo", png);
            }}
            disabled={disabled}
            data-testid="pick-logo"
          >
            <Icon name="image" size={16} />
            {values.logo ? t("watermark.changeLogo") : t("watermark.addLogo")}
          </button>
          {Boolean(values.logo) && (
            <>
              <img className="logo-thumb" src={String(values.logo)} alt="" />
              <button className="btn ghost small" onClick={() => onChange("logo", "")} disabled={disabled}>
                {t("watermark.removeLogo")}
              </button>
            </>
          )}
        </div>
      )}
      {file && preview && (
        <div className="preview-block">
          <p className="muted small-hint">{mode === "mosaic" ? t("watermark.mosaicHint") : t("watermark.previewHint")}</p>
          <div
            className={`image-preview ${mode === "mosaic" ? "drawable" : ""}`}
            ref={area}
            onPointerDown={(e) => {
              if (mode !== "mosaic" || disabled) return;
              try {
                e.currentTarget.setPointerCapture(e.pointerId);
              } catch {
                // 잡을 수 없는 포인터
              }
              start.current = at(e);
              setDraft({ ...start.current, w: 0, h: 0 });
            }}
            onPointerMove={(e) => {
              if (!start.current) return;
              const p = at(e);
              const s = start.current;
              setDraft({ x: Math.min(s.x, p.x), y: Math.min(s.y, p.y), w: Math.abs(p.x - s.x), h: Math.abs(p.y - s.y) });
            }}
            onPointerUp={() => {
              if (draft && draft.w > 0.01 && draft.h > 0.01) onChange("regions", [...regions, draft]);
              start.current = null;
              setDraft(null);
            }}
            data-testid="image-preview"
          >
            <img src={preview} alt="" draggable={false} />
            {mode === "mosaic" &&
              [...regions, ...(draft ? [draft] : [])].map((r, i) => (
                <span
                  key={i}
                  className="mosaic-rect"
                  style={{ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.w * 100}%`, height: `${r.h * 100}%` }}
                />
              ))}
          </div>
          {mode === "mosaic" && regions.length > 0 && (
            <div className="row">
              <span className="muted">{t("watermark.regionCount", { count: regions.length })}</span>
              <button className="btn ghost small" onClick={() => onChange("regions", regions.slice(0, -1))} disabled={disabled}>
                {t("watermark.undoRegion")}
              </button>
              <button className="btn ghost small" onClick={() => onChange("regions", [])} disabled={disabled}>
                {t("watermark.clearRegions")}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
