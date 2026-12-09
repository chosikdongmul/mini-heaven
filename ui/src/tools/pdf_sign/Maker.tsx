// 서명·도장 1단계: 직접 그리기 / 그림 불러오기 / 이름 도장 만들기 → 저장해 두고 골라 쓴다(다음에도 그대로 남음).
// 배경 없는 PNG로도 내보낼 수 있다(한글·워드 문서에 그림으로 넣을 때).
import { useEffect, useRef, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import type { ToolOptionsProps } from "../index";

type Tab = "draw" | "image" | "seal";

/** 그린 부분만 잘라 PNG로(빈 여백 없이) */
function trimmedPng(canvas: HTMLCanvasElement): string | null {
  const ctx = canvas.getContext("2d")!;
  const { width, height } = canvas;
  const data = ctx.getImageData(0, 0, width, height).data;
  let [minX, minY, maxX, maxY] = [width, height, -1, -1];
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[(y * width + x) * 4 + 3] > 10) {
        minX = Math.min(minX, x);
        maxX = Math.max(maxX, x);
        minY = Math.min(minY, y);
        maxY = Math.max(maxY, y);
      }
    }
  }
  if (maxX < 0) return null;
  const pad = 4;
  const out = document.createElement("canvas");
  out.width = maxX - minX + pad * 2;
  out.height = maxY - minY + pad * 2;
  out
    .getContext("2d")!
    .drawImage(
      canvas,
      minX - pad,
      minY - pad,
      out.width,
      out.height,
      0,
      0,
      out.width,
      out.height,
    );
  return out.toDataURL("image/png");
}

function SignaturePad({
  pen,
  onDone,
  disabled,
}: {
  pen: string;
  onDone: (png: string | null) => void;
  disabled: boolean;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);

  const pos = (e: React.PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect();
    return [
      ((e.clientX - r.left) * canvas.current!.width) / r.width,
      ((e.clientY - r.top) * canvas.current!.height) / r.height,
    ];
  };

  return (
    <div className="sign-pad-wrap">
      <div className="sign-pad-box">
        <canvas
          ref={canvas}
          className="sign-pad"
          width={720}
          height={260}
          onPointerDown={(e) => {
            if (disabled) return;
            try {
              e.currentTarget.setPointerCapture(e.pointerId);
            } catch {
              // 잡을 수 없는 포인터(시험용 가짜 이벤트 등)
            }
            drawing.current = true;
            const ctx = canvas.current!.getContext("2d")!;
            ctx.strokeStyle = pen;
            ctx.lineWidth = 7;
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            const [x, y] = pos(e);
            ctx.beginPath();
            ctx.moveTo(x, y);
            ctx.lineTo(x + 0.1, y);
            ctx.stroke();
          }}
          onPointerMove={(e) => {
            if (!drawing.current) return;
            const ctx = canvas.current!.getContext("2d")!;
            const [x, y] = pos(e);
            ctx.lineTo(x, y);
            ctx.stroke();
          }}
          onPointerUp={() => {
            drawing.current = false;
            onDone(trimmedPng(canvas.current!));
          }}
          data-testid="sign-pad"
        />
        <span className="sign-pad-hint">{t("sign.drawHere")}</span>
      </div>
      <button
        className="btn ghost small sign-clear"
        onClick={() => {
          const c = canvas.current!;
          c.getContext("2d")!.clearRect(0, 0, c.width, c.height);
          onDone(null);
        }}
        disabled={disabled}
      >
        {t("sign.clear")}
      </button>
    </div>
  );
}

export function SignatureMaker({
  tool,
  values,
  onChange,
  disabled,
}: ToolOptionsProps) {
  // 펜 색은 종이에 쓰는 색이라 테마와 상관없음(설정 파일의 pen 선택지)
  const pens = tool.options.find((o) => o.id === "pen")?.choices ?? [];
  const [saved, setSaved] = useState<{ id: string; image: string }[]>([]);
  const [tab, setTab] = useState<Tab>("draw");
  const [draft, setDraft] = useState<string | null>(null);
  const [pen, setPen] = useState(String(values.pen ?? pens[0]?.value ?? ""));
  const [sealText, setSealText] = useState("");
  const [sealShape, setSealShape] = useState("circle");
  const chosen = String(values.image ?? "");
  const [exported, setExported] = useState<string | null>(null);
  const [exportError, setExportError] = useState(false);

  const exportPng = async (image: string) => {
    const r = await (await getApi()).signature_export(image);
    if (r.path) {
      setExported(r.path);
      setExportError(false);
    } else if (r.error && r.error !== "canceled") {
      setExported(null);
      setExportError(true);
    }
  };

  const reload = async () => setSaved(await (await getApi()).signatures());
  useEffect(() => {
    void reload();
  }, []);

  // 이름 도장: 글자나 모양을 바꾸면 바로 다시 그린다
  useEffect(() => {
    if (tab !== "seal") return;
    if (!sealText.trim()) {
      setDraft(null);
      return;
    }
    let alive = true;
    void getApi()
      .then((api) => api.make_seal(sealText, sealShape))
      .then((r) => alive && setDraft(r.image ?? null));
    return () => {
      alive = false;
    };
  }, [tab, sealText, sealShape]);

  const keep = async () => {
    if (!draft) return;
    const r = await (await getApi()).signature_save(draft);
    if (r.id) {
      await reload();
      onChange("image", draft); // 만든 것을 바로 고른 것으로
      setDraft(null);
    }
  };

  const switchTab = (next: Tab) => {
    setTab(next);
    setDraft(null);
  };

  return (
    <div className="sign-maker">
      {saved.length > 0 && (
        <div className="sign-saved" data-testid="sign-saved">
          <p className="muted small-hint">{t("sign.savedHint")}</p>
          <div
            className="sign-saved-list"
            role="radiogroup"
            aria-label={t("sign.saved")}
          >
            {saved.map((s) => (
              <div
                key={s.id}
                className={`sign-saved-item ${s.image === chosen ? "on" : ""}`}
              >
                <button
                  role="radio"
                  aria-checked={s.image === chosen}
                  className="sign-saved-pick"
                  onClick={() => onChange("image", s.image)}
                  disabled={disabled}
                  data-testid="sign-saved-item"
                >
                  <img src={s.image} alt={t("sign.saved")} />
                </button>
                <div className="sign-saved-actions">
                  <button
                    className="link-btn sign-saved-export"
                    onClick={() => void exportPng(s.image)}
                    disabled={disabled}
                    title={t("sign.exportPngHint")}
                    data-testid="sign-export"
                  >
                    {t("sign.exportPng")}
                  </button>
                  <button
                    className="link-btn sign-saved-del"
                    onClick={async () => {
                      await (await getApi()).signature_delete(s.id);
                      if (s.image === chosen) onChange("image", "");
                      await reload();
                    }}
                    disabled={disabled}
                    aria-label={t("sign.delete")}
                  >
                    {t("sign.delete")}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="segmented sign-tabs" role="tablist">
        {(["draw", "image", "seal"] as Tab[]).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            className={tab === k ? "on" : ""}
            onClick={() => switchTab(k)}
            disabled={disabled}
            data-testid={`sign-tab-${k}`}
          >
            {t(
              k === "draw"
                ? "sign.tabDraw"
                : k === "image"
                  ? "sign.tabImage"
                  : "sign.tabSeal",
            )}
          </button>
        ))}
      </div>

      {tab === "draw" && (
        <>
          <div
            className="row sign-pens"
            role="radiogroup"
            aria-label={t("sign.pen")}
          >
            <span className="muted">{t("sign.pen")}</span>
            {pens.map((c) => (
              <button
                key={c.value}
                role="radio"
                aria-checked={pen === c.value}
                className={`chip ${pen === c.value ? "on" : ""}`}
                onClick={() => setPen(c.value)}
                disabled={disabled}
              >
                {c.label}
              </button>
            ))}
          </div>
          <SignaturePad pen={pen} onDone={setDraft} disabled={disabled} />
        </>
      )}

      {tab === "image" && (
        <div className="row">
          <button
            className="btn"
            onClick={async () => {
              const png = await (await getApi()).pick_stamp(true);
              if (png) setDraft(png);
            }}
            disabled={disabled}
            data-testid="pick-stamp"
          >
            <Icon name="image" size={16} />
            {t("sign.loadStamp")}
          </button>
          <span className="muted small-hint">{t("sign.loadStampHint")}</span>
        </div>
      )}

      {tab === "seal" && (
        <div className="row sign-seal-row">
          <input
            type="text"
            value={sealText}
            onChange={(e) => setSealText(e.target.value)}
            placeholder={t("sign.sealPlaceholder")}
            aria-label={t("sign.sealPlaceholder")}
            maxLength={4}
            disabled={disabled}
            data-testid="seal-text"
          />
          <div
            className="segmented"
            role="radiogroup"
            aria-label={t("sign.sealShape")}
          >
            {["circle", "square"].map((s) => (
              <button
                key={s}
                role="radio"
                aria-checked={sealShape === s}
                className={sealShape === s ? "on" : ""}
                onClick={() => setSealShape(s)}
                disabled={disabled}
              >
                {t(s === "circle" ? "sign.sealCircle" : "sign.sealSquare")}
              </button>
            ))}
          </div>
        </div>
      )}

      {draft && (
        <div className="row sign-draft">
          <img
            src={draft}
            alt={t("sign.preview")}
            className="sign-draft-img"
            data-testid="sign-draft"
          />
          <button
            className="btn primary"
            onClick={() => void keep()}
            disabled={disabled}
            data-testid="sign-keep"
          >
            {t("sign.keep")}
          </button>
          <button
            className="btn ghost"
            onClick={() => void exportPng(draft)}
            disabled={disabled}
            title={t("sign.exportPngHint")}
            data-testid="sign-draft-export"
          >
            <Icon name="download" size={16} />
            {t("sign.exportPng")}
          </button>
        </div>
      )}
      {exported && (
        <p className="sign-exported small-hint" data-testid="sign-exported">
          {t("sign.exported", {
            name: exported.split(/[\\/]/).pop() ?? exported,
          })}{" "}
          <button
            className="link-btn"
            onClick={async () => void (await getApi()).open_folder(exported)}
          >
            {t("tool.openFolder")}
          </button>
        </p>
      )}
      {exportError && (
        <p className="error-text small-hint">{t("sign.exportFailed")}</p>
      )}
      {!chosen && !draft && (
        <p className="muted small-hint">{t("sign.needSignature")}</p>
      )}
    </div>
  );
}
