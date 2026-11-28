// 서명·도장 3단계: 1단계에서 고른 서명·도장을 쪽 미리보기 위에서 끌어 자리와 크기를 정한다.
import { useEffect, useRef, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";

interface Box {
  x: number;
  y: number;
  w: number;
}

interface PageImage {
  src: string;
  width: number;
  height: number;
  index: number;
  count: number;
}

function Placement({ page, image, box, onBox, disabled }: { page: PageImage; image: string; box: Box; onBox: (b: Box) => void; disabled: boolean }) {
  const area = useRef<HTMLDivElement>(null);
  const drag = useRef<{ kind: "move" | "size"; startX: number; startY: number; box: Box } | null>(null);
  const [ratio, setRatio] = useState(0.4);

  useEffect(() => {
    const img = new Image();
    img.onload = () => setRatio(img.height / Math.max(img.width, 1));
    img.src = image;
  }, [image]);

  const pageRatio = page.height / page.width;
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const r = area.current!.getBoundingClientRect();
    const dx = (e.clientX - d.startX) / r.width;
    const dy = (e.clientY - d.startY) / r.height;
    if (d.kind === "move") {
      const hFrac = (d.box.w * ratio) / pageRatio;
      onBox({ ...d.box, x: Math.min(1 - d.box.w, Math.max(0, d.box.x + dx)), y: Math.min(1 - hFrac, Math.max(0, d.box.y + dy)) });
    } else {
      onBox({ ...d.box, w: Math.min(1 - d.box.x, Math.max(0.05, d.box.w + dx)) });
    }
  };
  const start = (kind: "move" | "size") => (e: React.PointerEvent) => {
    if (disabled) return;
    e.stopPropagation();
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // 잡을 수 없는 포인터
    }
    drag.current = { kind, startX: e.clientX, startY: e.clientY, box };
  };

  return (
    <div className="sign-page" ref={area} onPointerMove={onMove} onPointerUp={() => (drag.current = null)} data-testid="sign-page">
      <img src={page.src} alt="" draggable={false} />
      <div
        className="sign-box"
        style={{ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%` }}
        onPointerDown={start("move")}
        data-testid="sign-box"
      >
        <img src={image} alt="" draggable={false} />
        <span className="sign-resize" onPointerDown={start("size")} />
      </div>
    </div>
  );
}

export function SignPlacement({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const file = inputs[0];
  const which = String(values.pages ?? "last");
  const [page, setPage] = useState<PageImage | null>(null);
  const image = String(values.image ?? "");
  const box = (values.box as Box) ?? { x: 0.62, y: 0.82, w: 0.24 };

  useEffect(() => {
    if (!file) return;
    let alive = true;
    void getApi()
      .then((api) => api.pdf_page_image(file.path, which === "all" ? "first" : which))
      .then((p) => alive && setPage(p));
    return () => {
      alive = false;
    };
  }, [file, which]);

  return (
    <div className="pdf-protect">
      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />
      {!image && <p className="muted small-hint">{t("sign.chooseFirst")}</p>}
      {image && !file && <p className="muted small-hint">{t("sign.addPdfFirst")}</p>}
      {file && page && image && (
        <>
          <p className="muted small-hint">{t("sign.placeHint", { page: page.index + 1, count: page.count })}</p>
          <Placement page={page} image={image} box={box} onBox={(b) => onChange("box", b)} disabled={disabled} />
        </>
      )}
    </div>
  );
}
