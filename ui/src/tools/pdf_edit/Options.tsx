// PDF 편집: 넣은 PDF들의 쪽을 썸네일로 늘어놓고 끌어서 순서 바꾸기, 돌리기, 빼기.
// 아무것도 안 바꾸면 넣은 순서대로 모든 쪽(= 합치기).
import { useEffect, useMemo, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";

interface PageRef {
  file: number;
  page: number;
  rotate: number;
}

interface Thumbs {
  count: number;
  pages: string[];
  error?: string;
}

const DRAG = "application/x-mh-page";

export function PdfEditOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const [thumbs, setThumbs] = useState<Record<string, Thumbs>>({});
  const [dragging, setDragging] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const filesKey = inputs.map((f) => f.path).join("|");

  // 파일마다 썸네일 한 번씩
  useEffect(() => {
    let alive = true;
    for (const f of inputs) {
      if (thumbs[f.path]) continue;
      void getApi()
        .then((api) => api.pdf_thumbnails(f.path))
        .then((result) => alive && setThumbs((all) => ({ ...all, [f.path]: result })));
    }
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filesKey]);

  // 넣은 파일이 바뀌면(추가·순서 바꾸기·빼기) 편집을 처음부터
  useEffect(() => {
    if (values.pages_for !== filesKey) {
      onChange("pages_for", filesKey);
      onChange("pages", []);
    }
  }, [filesKey, values.pages_for, onChange]);

  const all: PageRef[] = useMemo(
    () => inputs.flatMap((f, file) => Array.from({ length: thumbs[f.path]?.count ?? 0 }, (_, page) => ({ file, page, rotate: 0 }))),
    [inputs, thumbs],
  );
  const edited = Array.isArray(values.pages) && (values.pages as PageRef[]).length > 0;
  const pages: PageRef[] = edited ? (values.pages as PageRef[]) : all;
  const set = (list: PageRef[]) => onChange("pages", list);
  const broken = inputs.filter((f) => thumbs[f.path]?.error);

  const move = (from: number, to: number) => {
    const list = [...pages];
    const [item] = list.splice(from, 1);
    list.splice(to, 0, item);
    set(list);
  };

  return (
    <div className="pdf-edit" data-testid="pdf-edit">
      {broken.map((f) => (
        <p key={f.path} className="error-text">
          {t(thumbs[f.path].error === "encrypted" ? "pdf.encrypted" : "pdf.unreadable", { name: f.name })}
        </p>
      ))}
      {inputs.length > 0 && (
        <>
          <div className="row pdf-edit-bar">
            <span className="muted">{t("pdf.pageCount", { count: pages.length })}</span>
            <span className="spacer" />
            {edited && (
              <button className="btn ghost small" onClick={() => set([])} disabled={disabled} data-testid="pages-reset">
                <Icon name="refresh" size={16} />
                {t("pdf.reset")}
              </button>
            )}
          </div>
          <div className="page-grid" data-testid="page-grid">
            {pages.map((p, i) => {
              const src = thumbs[inputs[p.file]?.path]?.pages[p.page];
              return (
                <div
                  key={`${p.file}-${p.page}-${i}`}
                  className={`page-card ${dragging === i ? "dragging" : ""} ${over === i && dragging !== i ? "drop-target" : ""}`}
                  draggable={!disabled}
                  onDragStart={(e) => {
                    e.dataTransfer.setData(DRAG, String(i));
                    e.dataTransfer.effectAllowed = "move";
                    setDragging(i);
                  }}
                  onDragOver={(e) => {
                    if (dragging === null) return;
                    e.preventDefault();
                    setOver(i);
                  }}
                  onDrop={(e) => {
                    if (dragging === null) return;
                    e.preventDefault();
                    e.stopPropagation();
                    move(dragging, i);
                    setDragging(null);
                    setOver(null);
                  }}
                  onDragEnd={() => {
                    setDragging(null);
                    setOver(null);
                  }}
                  data-testid={`page-${i}`}
                >
                  <div className="page-thumb">
                    {src && <img src={src} alt="" draggable={false} style={{ transform: `rotate(${p.rotate}deg)` }} />}
                  </div>
                  <div className="page-label">
                    <span className="page-no">{i + 1}</span>
                    <span className="muted">
                      {inputs.length > 1 ? t("pdf.fromFile", { file: p.file + 1, page: p.page + 1 }) : t("pdf.page", { page: p.page + 1 })}
                    </span>
                  </div>
                  <div className="page-actions">
                    <button
                      className="icon-btn"
                      onClick={() => set(pages.map((q, j) => (j === i ? { ...q, rotate: (q.rotate + 90) % 360 } : q)))}
                      disabled={disabled}
                      aria-label={t("pdf.rotate")}
                      title={t("pdf.rotate")}
                      data-testid={`rotate-${i}`}
                    >
                      <Icon name="refresh" size={16} />
                    </button>
                    <button
                      className="icon-btn"
                      onClick={() => set(pages.filter((_, j) => j !== i))}
                      disabled={disabled || pages.length <= 1}
                      aria-label={t("pdf.remove")}
                      title={t("pdf.remove")}
                      data-testid={`remove-${i}`}
                    >
                      <Icon name="close" size={16} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
          <p className="muted small-hint">{t("pdf.hint")}</p>
        </>
      )}
      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />
    </div>
  );
}
