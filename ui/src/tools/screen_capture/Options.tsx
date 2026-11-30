// 화면 캡처: 찍기(전체·영역·창) → 표시하기(펜·직선·화살표·네모·동그라미·자·번호·글자·모자이크) → 저장(클립보드에도).
// '선택'으로 그린 표시를 눌러 고르고 끌어 옮기거나(Delete 지우기, 화살표 키로 조금씩), 색을 바꿀 수 있다.
// 되돌리기·다시 하기는 '표시 목록의 상태'를 쌓아 두는 방식이라 그리기·옮기기·지우기·모두 지우기가 모두 되돌려진다.
// 창은 덮개 화면에서 마우스를 올려 테두리가 생긴 창을 눌러 고른다.
// 표시는 모두 찍은 그림의 실제 픽셀 기준으로 기억하고, 캔버스에 그린 그대로 PNG로 만들어 image 옵션에 담는다.
// 색은 종이에 그리는 색이라 테마와 상관없다: 설정 파일(manifest)의 color·ink 선택지에서 가져온다.
import { useCallback, useEffect, useRef, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import type { CaptureShot } from "../../types";
import type { ToolOptionsProps } from "../index";
import { CaptureHistory } from "./History";
import { pasteFromClipboard } from "../../store";
import { useClipboardStatus } from "../../shell/usePaste";

const TOOLS = [
  "select",
  "pen",
  "line",
  "arrow",
  "box",
  "ellipse",
  "ruler",
  "number",
  "text",
  "mosaic",
] as const;
type Kind = (typeof TOOLS)[number];
type Pt = [number, number];
const HISTORY_STEPS = 60; // 되돌리기 몇 번까지

interface Mark {
  kind: Kind;
  pts: Pt[];
  color: string;
  size: number; // 굵기 1~10
  font?: number; // 글자 크기 1~10(자·번호·글자), 없으면 5
  text?: string;
}

/** 굵기 1~10 → 실제 픽셀(큰 화면일수록 굵게) */
const strokeOf = (size: number, imgWidth: number) =>
  Math.max(1, size * Math.max(1, imgWidth / 1400) * 1.6);
/** 글자 크기 1~10 → 실제 픽셀(큰 화면일수록 크게) */
const fontPx = (font: number | undefined, imgWidth: number) =>
  Math.round((8 + (font ?? 5) * 4) * Math.max(1, imgWidth / 1400));
const fontFamily = () =>
  getComputedStyle(document.documentElement)
    .getPropertyValue("--mh-font")
    .trim() || "sans-serif";

function measure(a: Pt, b: Pt) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const length = Math.round(Math.hypot(dx, dy));
  let angle = Math.round((-Math.atan2(dy, dx) * 180) / Math.PI); // 수학 방향: 오른쪽 0°, 위로 돌면 +
  if (angle < 0) angle += 360;
  return {
    length,
    angle: angle % 360,
    w: Math.round(Math.abs(dx)),
    h: Math.round(Math.abs(dy)),
  };
}

/** Shift: 선은 15° 단위로, 네모·동그라미는 정사각·정원으로 */
function snap(kind: Kind, a: Pt, b: Pt): Pt {
  if (kind === "line" || kind === "arrow" || kind === "ruler") {
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const step = Math.PI / 12;
    const ang = Math.round(Math.atan2(b[1] - a[1], b[0] - a[0]) / step) * step;
    return [a[0] + Math.cos(ang) * len, a[1] + Math.sin(ang) * len];
  }
  if (kind === "box" || kind === "ellipse" || kind === "mosaic") {
    const side = Math.max(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
    return [
      a[0] + Math.sign(b[0] - a[0] || 1) * side,
      a[1] + Math.sign(b[1] - a[1] || 1) * side,
    ];
  }
  return b;
}

/** 밝은 색 위에는 어두운 테두리, 어두운 색 위에는 밝은 테두리 */
function haloFor(color: string, ink: { light: string; dark: string }) {
  const v = parseInt(color.slice(1, 7), 16);
  const lum =
    (0.299 * ((v >> 16) & 255) + 0.587 * ((v >> 8) & 255) + 0.114 * (v & 255)) /
    255;
  return lum > 0.6 ? ink.dark : ink.light;
}

function label(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  px: number,
  color: string,
  halo: string,
) {
  ctx.font = `700 ${px}px ${fontFamily()}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  ctx.lineWidth = Math.max(3, px / 4);
  ctx.strokeStyle = halo;
  ctx.strokeText(text, x, y);
  ctx.fillStyle = color;
  ctx.fillText(text, x, y);
}

function drawMark(
  ctx: CanvasRenderingContext2D,
  base: HTMLImageElement,
  m: Mark,
  ink: { light: string; dark: string },
  n: number,
) {
  const W = base.naturalWidth;
  const lw = strokeOf(m.size, W);
  const [a, b] = [m.pts[0], m.pts[m.pts.length - 1]];
  const [x, y, w, h] = [
    Math.min(a[0], b[0]),
    Math.min(a[1], b[1]),
    Math.abs(b[0] - a[0]),
    Math.abs(b[1] - a[1]),
  ];
  ctx.save();
  ctx.strokeStyle = m.color;
  ctx.fillStyle = m.color;
  ctx.lineWidth = lw;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  switch (m.kind) {
    case "mosaic": {
      if (w < 2 || h < 2) break;
      const block = Math.max(6, Math.round(W / 120));
      const small = document.createElement("canvas");
      small.width = Math.max(1, Math.round(w / block));
      small.height = Math.max(1, Math.round(h / block));
      small
        .getContext("2d")!
        .drawImage(base, x, y, w, h, 0, 0, small.width, small.height);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(small, 0, 0, small.width, small.height, x, y, w, h);
      break;
    }
    case "pen": {
      ctx.beginPath();
      m.pts.forEach(([px, py], i) =>
        i ? ctx.lineTo(px, py) : ctx.moveTo(px, py),
      );
      if (m.pts.length === 1) ctx.lineTo(a[0] + 0.1, a[1]);
      ctx.stroke();
      break;
    }
    case "box":
      ctx.strokeRect(x, y, w, h);
      break;
    case "ellipse":
      ctx.beginPath();
      ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2);
      ctx.stroke();
      break;
    case "line":
    case "ruler":
    case "arrow": {
      const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
      const head = lw * 4.5;
      const end: Pt =
        m.kind === "arrow"
          ? [
              b[0] - Math.cos(ang) * head * 0.8,
              b[1] - Math.sin(ang) * head * 0.8,
            ]
          : b;
      ctx.beginPath();
      ctx.moveTo(a[0], a[1]);
      ctx.lineTo(end[0], end[1]);
      ctx.stroke();
      if (m.kind === "arrow") {
        ctx.beginPath();
        ctx.moveTo(b[0], b[1]);
        ctx.lineTo(
          b[0] - head * Math.cos(ang - 0.45),
          b[1] - head * Math.sin(ang - 0.45),
        );
        ctx.lineTo(
          b[0] - head * Math.cos(ang + 0.45),
          b[1] - head * Math.sin(ang + 0.45),
        );
        ctx.closePath();
        ctx.fill();
      }
      if (m.kind === "ruler") {
        // 양 끝 눈금 + 가운데에 길이·각도
        const tick = lw * 3;
        for (const p of [a, b]) {
          ctx.beginPath();
          ctx.moveTo(p[0] - Math.sin(ang) * tick, p[1] + Math.cos(ang) * tick);
          ctx.lineTo(p[0] + Math.sin(ang) * tick, p[1] - Math.cos(ang) * tick);
          ctx.stroke();
        }
        const { length, angle } = measure(a, b);
        const px = fontPx(m.font, W);
        const off = px * 0.9 + lw;
        label(
          ctx,
          `${length}px · ${angle}°`,
          (a[0] + b[0]) / 2 + Math.sin(ang) * off,
          (a[1] + b[1]) / 2 - Math.cos(ang) * off,
          px,
          m.color,
          haloFor(m.color, ink),
        );
      }
      break;
    }
    case "number": {
      const r = Math.max(10, fontPx(m.font, W) * 0.75);
      ctx.beginPath();
      ctx.arc(a[0], a[1], r, 0, Math.PI * 2);
      ctx.fill();
      ctx.lineWidth = Math.max(2, r / 7);
      ctx.strokeStyle = haloFor(m.color, ink);
      ctx.stroke();
      ctx.font = `700 ${Math.round(r * 1.15)}px ${fontFamily()}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = haloFor(m.color, ink);
      ctx.fillText(String(n), a[0], a[1] + r * 0.06);
      break;
    }
    case "text": {
      const px = fontPx(m.font, W);
      ctx.font = `700 ${px}px ${fontFamily()}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.lineJoin = "round";
      ctx.lineWidth = Math.max(3, px / 5);
      ctx.strokeStyle = haloFor(m.color, ink);
      (m.text ?? "").split("\n").forEach((line, i) => {
        ctx.strokeText(line, a[0], a[1] + i * px * 1.25);
        ctx.fillText(line, a[0], a[1] + i * px * 1.25);
      });
      break;
    }
  }
  ctx.restore();
}

/** 표시가 차지하는 네모(그림 픽셀) */
function boundsOf(
  ctx: CanvasRenderingContext2D,
  m: Mark,
  W: number,
): [number, number, number, number] {
  const lw = strokeOf(m.size, W);
  if (m.kind === "number") {
    const r = Math.max(10, fontPx(m.font, W) * 0.75);
    return [m.pts[0][0] - r, m.pts[0][1] - r, m.pts[0][0] + r, m.pts[0][1] + r];
  }
  if (m.kind === "text") {
    const px = fontPx(m.font, W);
    ctx.save();
    ctx.font = `700 ${px}px ${fontFamily()}`;
    const lines = (m.text ?? "").split("\n");
    const w = Math.max(...lines.map((l) => ctx.measureText(l).width));
    ctx.restore();
    return [
      m.pts[0][0],
      m.pts[0][1],
      m.pts[0][0] + w,
      m.pts[0][1] + px * 1.25 * lines.length,
    ];
  }
  const xs = m.pts.map((q) => q[0]);
  const ys = m.pts.map((q) => q[1]);
  let pad = lw / 2;
  if (m.kind === "ruler") pad += fontPx(m.font, W) * 1.6; // 길이·각도 글자까지
  if (m.kind === "arrow") pad += lw * 2;
  return [
    Math.min(...xs) - pad,
    Math.min(...ys) - pad,
    Math.max(...xs) + pad,
    Math.max(...ys) + pad,
  ];
}

function segDist(q: Pt, a: Pt, b: Pt) {
  const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
  const len = dx * dx + dy * dy;
  const tt = len
    ? Math.max(0, Math.min(1, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / len))
    : 0;
  return Math.hypot(q[0] - (a[0] + tt * dx), q[1] - (a[1] + tt * dy));
}

/** 누른 곳에 있는 맨 위 표시의 번호(없으면 -1) */
function hitTest(
  ctx: CanvasRenderingContext2D,
  marks: Mark[],
  q: Pt,
  W: number,
): number {
  const tol = Math.max(8, W / 160);
  for (let i = marks.length - 1; i >= 0; i--) {
    const m = marks[i];
    if (
      m.kind === "pen" ||
      m.kind === "line" ||
      m.kind === "arrow" ||
      m.kind === "ruler"
    ) {
      const lw = strokeOf(m.size, W);
      for (let k = 1; k < m.pts.length; k++)
        if (segDist(q, m.pts[k - 1], m.pts[k]) <= tol + lw / 2) return i;
      if (
        m.pts.length === 1 &&
        Math.hypot(q[0] - m.pts[0][0], q[1] - m.pts[0][1]) <= tol + lw
      )
        return i;
      if (m.kind !== "ruler") continue;
    }
    const [x0, y0, x1, y1] = boundsOf(ctx, m, W);
    if (
      q[0] >= x0 - tol &&
      q[0] <= x1 + tol &&
      q[1] >= y0 - tol &&
      q[1] <= y1 + tol
    )
      return i;
  }
  return -1;
}

const moved = (m: Mark, dx: number, dy: number): Mark => ({
  ...m,
  pts: m.pts.map(([x, y]) => [x + dx, y + dy] as Pt),
});

function paintAll(
  ctx: CanvasRenderingContext2D,
  base: HTMLImageElement,
  marks: Mark[],
  ink: { light: string; dark: string },
) {
  ctx.drawImage(base, 0, 0);
  let n = 0;
  for (const m of marks)
    drawMark(ctx, base, m, ink, m.kind === "number" ? ++n : 0);
}

/** 저장해 둔 표시 → 지금 상태·되돌리기·다시 하기. 예전 형식(marks + redo 목록)도 읽는다 */
function savedState(
  marks: Mark[] = [],
  past?: Mark[][],
  future?: Mark[][],
  redo?: Mark[],
) {
  if (past || future) return { marks, past: past ?? [], future: future ?? [] };
  const oldFuture: Mark[][] = [];
  let cur = marks;
  for (const m of [...(redo ?? [])].reverse()) {
    cur = [...cur, m];
    oldFuture.push(cur);
  }
  return {
    marks,
    past: marks.map((_, i) => marks.slice(0, i)),
    future: oldFuture.reverse(),
  };
}

export function CaptureOptions({
  tool,
  values,
  onChange,
  disabled,
}: ToolOptionsProps) {
  const shotUrl = String(values.shot_url ?? "");
  const shotId = String(values.shot_id ?? "");
  const clip = useClipboardStatus();
  const restore = useRef<{
    marks: Mark[];
    past: Mark[][];
    future: Mark[][];
  } | null>(null); // 지난 캡처를 열 때 되살릴 표시
  const [historyKey, setHistoryKey] = useState(0);
  const colors = tool.options.find((o) => o.id === "color")?.choices ?? [];
  const inks = tool.options.find((o) => o.id === "ink")?.choices ?? [];
  const ink = { light: inks[0]?.value ?? "", dark: inks[1]?.value ?? "" };
  const color = String(values.color ?? colors[0]?.value ?? "");
  const [base, setBase] = useState<HTMLImageElement | null>(null);
  const [marks, setMarks] = useState<Mark[]>([]);
  const [past, setPast] = useState<Mark[][]>([]); // 되돌리기: 예전 상태들
  const [future, setFuture] = useState<Mark[][]>([]); // 다시 하기: 되돌린 상태들
  const [selected, setSelected] = useState(-1); // '선택'으로 고른 표시
  const [hover, setHover] = useState(false);
  const dragSel = useRef<{ start: Pt; orig: Mark; moved: boolean } | null>(
    null,
  );
  const [kind, setKind] = useState<Kind>("arrow");
  const [size, setSize] = useState(4);
  const [font, setFont] = useState(5);
  const textBox = useRef<HTMLInputElement>(null);
  const typingSince = useRef(0);
  const [busy, setBusy] = useState(false);
  const [readout, setReadout] = useState<string | null>(null);
  const [typing, setTyping] = useState<{
    at: Pt;
    left: number;
    top: number;
    text: string;
  } | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const draft = useRef<Mark | null>(null);

  // 찍은 그림 불러오기(미리보기 서버, 캔버스에서 내보낼 수 있게 crossOrigin)
  useEffect(() => {
    setMarks([]);
    setPast([]);
    setFuture([]);
    setSelected(-1);
    if (!shotUrl) {
      setBase(null);
      return;
    }
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const saved = restore.current;
      restore.current = null;
      if (saved) {
        setMarks(saved.marks);
        setPast(saved.past);
        setFuture(saved.future);
      }
      setBase(img);
    };
    img.src = shotUrl;
  }, [shotUrl]);

  // 표시(그린 것)와 다시 하기 목록을 지난 캡처 기록에 저장(원본 그림은 그대로). 다시 열면 되돌리기·다시 하기도 이어진다
  const loaded = useRef("");
  useEffect(() => {
    if (!shotId || !base || base.src !== shotUrl) return; // 새 그림이 다 열린 뒤에만(이전 그림의 표시를 새 기록에 쓰지 않게)
    if (loaded.current !== shotId) {
      loaded.current = shotId; // 막 연 것은 저장하지 않음
      return;
    }
    const timer = setTimeout(() => {
      void getApi()
        .then((api) => api.capture_save_marks(shotId, { marks, past, future }))
        .then(() => setHistoryKey((k) => k + 1));
    }, 500);
    return () => clearTimeout(timer);
  }, [marks, past, future, shotId, base, shotUrl]);

  const openSaved = async (id: string) => {
    const item = await (await getApi()).capture_open(id);
    if (!item) return;
    const saved = savedState(
      item.marks as Mark[],
      item.past as Mark[][] | undefined,
      item.future as Mark[][] | undefined,
      item.redo as Mark[] | undefined,
    );
    loaded.current = "";
    setSelected(-1);
    if (item.url === shotUrl) {
      setMarks(saved.marks);
      setPast(saved.past);
      setFuture(saved.future);
    } else restore.current = saved;
    onChange("shot", item.path);
    onChange("shot_url", item.url);
    onChange("shot_id", item.id);
  };

  const paint = useCallback(
    (extra?: Mark | null, list?: Mark[]) => {
      const c = canvas.current;
      if (!c || !base) return;
      if (c.width !== base.naturalWidth) c.width = base.naturalWidth;
      if (c.height !== base.naturalHeight) c.height = base.naturalHeight;
      const ctx = c.getContext("2d")!;
      const shown = list ?? marks;
      paintAll(ctx, base, extra ? [...shown, extra] : shown, ink);
      const sel = shown[selected];
      if (kind === "select" && sel) {
        // 고른 표시 둘레에 점선(화면에만 보임, 저장하는 그림에는 안 들어감)
        const [x0, y0, x1, y1] = boundsOf(ctx, sel, base.naturalWidth);
        const w = Math.max(2, base.naturalWidth / 700);
        ctx.save();
        ctx.lineWidth = w;
        ctx.setLineDash([w * 4, w * 3]);
        ctx.strokeStyle = ink.dark;
        ctx.strokeRect(
          x0 - w * 3,
          y0 - w * 3,
          x1 - x0 + w * 6,
          y1 - y0 + w * 6,
        );
        ctx.lineDashOffset = w * 3.5;
        ctx.strokeStyle = ink.light;
        ctx.strokeRect(
          x0 - w * 3,
          y0 - w * 3,
          x1 - x0 + w * 6,
          y1 - y0 + w * 6,
        );
        ctx.restore();
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [base, marks, ink.light, ink.dark, selected, kind],
  );

  useEffect(() => {
    paint();
  }, [paint]);

  // 저장할 그림: 선택 점선 없이 따로 그려서 내보낸다(표시가 바뀔 때만)
  useEffect(() => {
    if (!base) return;
    if (!marks.length) {
      onChange("image", "");
      return;
    }
    const out = document.createElement("canvas");
    out.width = base.naturalWidth;
    out.height = base.naturalHeight;
    paintAll(out.getContext("2d")!, base, marks, ink);
    onChange("image", out.toDataURL("image/png"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base, marks]);

  /** 표시 목록을 바꾸고(새 상태), 예전 상태는 되돌리기에 쌓는다 */
  const commit = (next: Mark[]) => {
    setPast([...past, marks].slice(-HISTORY_STEPS));
    setFuture([]);
    setMarks(next);
  };
  const add = (m: Mark) => commit([...marks, m]);
  const undo = () => {
    if (!past.length) return;
    setFuture([...future, marks]);
    setMarks(past[past.length - 1]);
    setPast(past.slice(0, -1));
    setSelected(-1);
  };
  const again = () => {
    if (!future.length) return;
    setPast([...past, marks].slice(-HISTORY_STEPS));
    setMarks(future[future.length - 1]);
    setFuture(future.slice(0, -1));
    setSelected(-1);
  };

  // Ctrl+Z 되돌리기, Ctrl+Y·Ctrl+Shift+Z 다시 하기 (글자를 쓰는 중에는 그 칸이 먼저)
  useEffect(() => {
    if (!base) return;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (
        tag !== "INPUT" &&
        tag !== "TEXTAREA" &&
        kind === "select" &&
        marks[selected]
      ) {
        if (e.key === "Delete" || e.key === "Backspace") {
          e.preventDefault();
          commit(marks.filter((_, i) => i !== selected));
          setSelected(-1);
          return;
        }
        const step = e.shiftKey ? 10 : 1;
        const d: Record<string, [number, number]> = {
          ArrowLeft: [-step, 0],
          ArrowRight: [step, 0],
          ArrowUp: [0, -step],
          ArrowDown: [0, step],
        };
        if (d[e.key]) {
          e.preventDefault();
          commit(
            marks.map((m, i) => (i === selected ? moved(m, ...d[e.key]) : m)),
          );
          return;
        }
      }
      if (
        !e.ctrlKey ||
        (e.target as HTMLElement)?.tagName === "INPUT" ||
        (e.target as HTMLElement)?.tagName === "TEXTAREA"
      )
        return;
      const k = e.key.toLowerCase();
      if (k === "z" && !e.shiftKey) {
        e.preventDefault();
        undo();
      } else if (k === "y" || (k === "z" && e.shiftKey)) {
        e.preventDefault();
        again();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const [screens, setScreens] = useState<
    { index: number; width: number; height: number; primary: boolean }[]
  >([]);
  useEffect(() => {
    void getApi()
      .then((api) => api.capture_monitors())
      .then(setScreens);
  }, []);

  const take = async (how: string, monitor?: number) => {
    setBusy(true);
    try {
      const shot: CaptureShot | null = await (
        await getApi()
      ).capture(how, null, monitor);
      if (shot) {
        onChange("shot", shot.path);
        onChange("shot_url", shot.url);
        onChange("shot_id", shot.id ?? "");
        setHistoryKey((k) => k + 1);
      }
    } finally {
      setBusy(false);
    }
  };

  const pos = (e: React.PointerEvent): Pt => {
    const r = canvas.current!.getBoundingClientRect();
    return [
      ((e.clientX - r.left) * canvas.current!.width) / r.width,
      ((e.clientY - r.top) * canvas.current!.height) / r.height,
    ];
  };

  const describe = (m: Mark): string | null => {
    const [a, b] = [m.pts[0], m.pts[m.pts.length - 1]];
    const { length, angle, w, h } = measure(a, b);
    if (m.kind === "line" || m.kind === "arrow" || m.kind === "ruler")
      return t("capture.measureLine", { length, angle });
    if (m.kind === "box" || m.kind === "ellipse" || m.kind === "mosaic")
      return t("capture.measureBox", { w, h });
    return null;
  };

  // 글자 칸이 생기면 바로 그 칸에 입력되게(누른 그 클릭이 초점을 가져가지 않게 한 뒤 직접 맞춘다)
  useEffect(() => {
    if (typing) setTimeout(() => textBox.current?.focus(), 0);
  }, [typing !== null]); // eslint-disable-line react-hooks/exhaustive-deps

  const commitText = () => {
    if (typing && typing.text.trim())
      add({
        kind: "text",
        pts: [typing.at],
        color,
        size,
        font,
        text: typing.text,
      });
    setTyping(null);
  };

  return (
    <div className="capture">
      <div className="row capture-buttons">
        <button
          className="btn"
          onClick={() => void take("full")}
          disabled={busy || disabled}
          data-testid="capture-full"
        >
          <Icon name="image" size={16} />
          {screens.length > 1
            ? t("capture.fullAll", { n: screens.length })
            : t("capture.full")}
        </button>
        {screens.length > 1 &&
          screens.map((m) => (
            <button
              key={m.index}
              className="btn small ghost"
              onClick={() => void take("full", m.index)}
              disabled={busy || disabled}
              title={t("capture.screenSize", { w: m.width, h: m.height })}
              data-testid={`capture-screen-${m.index}`}
            >
              {m.primary
                ? t("capture.screenMain", { n: m.index })
                : t("capture.screen", { n: m.index })}
            </button>
          ))}
        <button
          className="btn"
          onClick={() => void take("region")}
          disabled={busy || disabled}
          data-testid="capture-region"
        >
          <Icon name="plus" size={16} />
          {t("capture.region")}
        </button>
        <button
          className="btn"
          onClick={() => void take("window")}
          disabled={busy || disabled}
          data-testid="capture-window"
        >
          <Icon name="etc" size={16} />
          {t("capture.window")}
        </button>
        <button
          className="btn"
          onClick={async () => {
            setBusy(true);
            try {
              if (await pasteFromClipboard()) setHistoryKey((k) => k + 1);
            } finally {
              setBusy(false);
            }
          }}
          disabled={busy || disabled || !(clip.image || clip.files)}
          title={t("capture.fromClipboardTip")}
          data-testid="capture-clipboard"
        >
          {t("capture.fromClipboard")}
        </button>
      </div>
      {!shotUrl && <p className="muted small-hint">{t("capture.hint")}</p>}
      {base && (
        <>
          <div
            className="annot-bar"
            role="toolbar"
            aria-label={t("capture.tools")}
          >
            <div
              className="segmented annot-tools"
              role="radiogroup"
              aria-label={t("capture.tools")}
            >
              {TOOLS.map((k) => (
                <button
                  key={k}
                  role="radio"
                  aria-checked={kind === k}
                  className={kind === k ? "on" : ""}
                  onClick={() => {
                    commitText();
                    setKind(k);
                    setSelected(-1);
                  }}
                  title={t(`capture.tip.${k}`)}
                  data-testid={`annot-${k}`}
                >
                  {t(`capture.tool.${k}`)}
                </button>
              ))}
            </div>
            <div className="annot-row">
              <div
                className="annot-colors"
                role="radiogroup"
                aria-label={t("capture.color")}
              >
                {colors.map((c) => (
                  <button
                    key={c.value}
                    role="radio"
                    aria-checked={color === c.value}
                    aria-label={c.label}
                    title={c.label}
                    className={`annot-color ${color === c.value ? "on" : ""}`}
                    style={{ background: c.value }}
                    onClick={() => {
                      onChange("color", c.value);
                      if (
                        kind === "select" &&
                        marks[selected] &&
                        marks[selected].color !== c.value
                      )
                        commit(
                          marks.map((m, i) =>
                            i === selected ? { ...m, color: c.value } : m,
                          ),
                        );
                    }}
                    disabled={disabled}
                  />
                ))}
              </div>
              <label className="annot-size">
                <span className="muted">{t("capture.size")}</span>
                <input
                  type="range"
                  min={1}
                  max={10}
                  step={1}
                  value={size}
                  onChange={(e) => setSize(Number(e.target.value))}
                  disabled={disabled}
                  data-testid="annot-size"
                />
                <span className="annot-size-value">{size}</span>
              </label>
              <label className="annot-size" title={t("capture.fontSizeTip")}>
                <span className="muted">{t("capture.fontSize")}</span>
                <input
                  type="range"
                  min={1}
                  max={10}
                  step={1}
                  value={font}
                  onChange={(e) => setFont(Number(e.target.value))}
                  disabled={disabled}
                  data-testid="annot-font"
                />
                <span className="annot-size-value">{font}</span>
              </label>
              <div className="annot-actions">
                <button
                  className="btn ghost small"
                  onClick={undo}
                  disabled={!past.length || disabled}
                  title={t("capture.undoKey")}
                  data-testid="annot-undo"
                >
                  {t("capture.undo")}
                </button>
                <button
                  className="btn ghost small"
                  onClick={again}
                  disabled={!future.length || disabled}
                  title={t("capture.redoKey")}
                  data-testid="annot-redo"
                >
                  {t("capture.redo")}
                </button>
                <button
                  className="btn ghost small"
                  onClick={() => {
                    commit([]); // 모두 지우기도 되돌릴 수 있다
                    setSelected(-1);
                  }}
                  disabled={!marks.length || disabled}
                >
                  {t("capture.clear")}
                </button>
              </div>
            </div>
          </div>
          <div className="capture-stage">
            <canvas
              ref={canvas}
              className={`capture-canvas tool-${kind}${kind === "select" && hover ? " can-move" : ""}`}
              onPointerDown={(e) => {
                if (disabled) return;
                const p = pos(e);
                if (kind === "select") {
                  const i = hitTest(
                    canvas.current!.getContext("2d")!,
                    marks,
                    p,
                    base.naturalWidth,
                  );
                  setSelected(i);
                  if (i < 0) return;
                  try {
                    e.currentTarget.setPointerCapture(e.pointerId);
                  } catch {
                    // 잡을 수 없는 포인터
                  }
                  dragSel.current = { start: p, orig: marks[i], moved: false };
                  return;
                }
                if (kind === "text") {
                  e.preventDefault(); // 이 클릭이 초점을 캔버스 쪽으로 옮겨 글자 칸이 바로 닫히지 않게
                  commitText();
                  typingSince.current = Date.now();
                  const stage =
                    canvas.current!.parentElement!.getBoundingClientRect();
                  setTyping({
                    at: p,
                    left: e.clientX - stage.left,
                    top: e.clientY - stage.top,
                    text: "",
                  });
                  return;
                }
                if (kind === "number") {
                  add({ kind, pts: [p], color, size, font });
                  return;
                }
                try {
                  e.currentTarget.setPointerCapture(e.pointerId);
                } catch {
                  // 잡을 수 없는 포인터
                }
                draft.current = { kind, pts: [p, p], color, size, font };
              }}
              onMouseDown={(e) => kind === "text" && e.preventDefault()}
              onPointerMove={(e) => {
                if (kind === "select") {
                  const q = pos(e);
                  const ds = dragSel.current;
                  if (!ds) {
                    setHover(
                      hitTest(
                        canvas.current!.getContext("2d")!,
                        marks,
                        q,
                        base.naturalWidth,
                      ) >= 0,
                    );
                    return;
                  }
                  const [dx, dy] = [q[0] - ds.start[0], q[1] - ds.start[1]];
                  if (Math.hypot(dx, dy) > 1) ds.moved = true;
                  paint(
                    null,
                    marks.map((m, i) =>
                      i === selected ? moved(ds.orig, dx, dy) : m,
                    ),
                  );
                  return;
                }
                const d = draft.current;
                if (!d) return;
                let p = pos(e);
                if (d.kind === "pen") d.pts = [...d.pts, p];
                else {
                  if (e.shiftKey) p = snap(d.kind, d.pts[0], p);
                  d.pts = [d.pts[0], p];
                }
                setReadout(describe(d));
                paint(d);
              }}
              onPointerUp={(e) => {
                const ds = dragSel.current;
                if (ds) {
                  dragSel.current = null;
                  if (ds.moved) {
                    const q = pos(e);
                    commit(
                      marks.map((m, i) =>
                        i === selected
                          ? moved(
                              ds.orig,
                              q[0] - ds.start[0],
                              q[1] - ds.start[1],
                            )
                          : m,
                      ),
                    );
                  } else paint();
                  return;
                }
                const m = draft.current;
                draft.current = null;
                setReadout(null);
                if (!m) return;
                const [a, b] = [m.pts[0], m.pts[m.pts.length - 1]];
                if (
                  m.kind === "pen"
                    ? m.pts.length > 1
                    : Math.hypot(b[0] - a[0], b[1] - a[1]) > 6
                )
                  add(m);
                else paint();
              }}
              data-testid="capture-canvas"
            />
            {typing && (
              <input
                ref={textBox}
                className="annot-text-input"
                style={{ left: typing.left, top: typing.top }}
                autoFocus
                value={typing.text}
                placeholder={t("capture.textPlaceholder")}
                aria-label={t("capture.textPlaceholder")}
                onChange={(e) => setTyping({ ...typing, text: e.target.value })}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing) return; // 한글 조합 중의 Enter 는 글자를 마저 만드는 것
                  if (e.key === "Enter") commitText();
                  if (e.key === "Escape") setTyping(null);
                }}
                onBlur={(e) => {
                  // 칸이 생기자마자 초점이 빠지면(누른 클릭의 뒤처리) 다시 가져온다
                  if (Date.now() - typingSince.current < 400) {
                    const box = e.currentTarget;
                    setTimeout(() => box.focus(), 0);
                    return;
                  }
                  commitText();
                }}
                data-testid="annot-text-input"
              />
            )}
          </div>
          <p
            className="muted small-hint annot-readout"
            data-testid="annot-readout"
            aria-live="polite"
          >
            {readout ??
              t("capture.sizeHint", {
                w: base.naturalWidth,
                h: base.naturalHeight,
              })}
          </p>
        </>
      )}
      <CaptureHistory
        current={shotId}
        refresh={historyKey}
        onOpen={(id) => void openSaved(id)}
        onDeleted={(ids) => {
          if (ids.includes(shotId)) {
            onChange("shot", "");
            onChange("shot_url", "");
            onChange("shot_id", "");
          }
        }}
        disabled={disabled}
      />
      <OptionsForm
        options={tool.options}
        values={values}
        onChange={onChange}
        disabled={disabled}
      />
    </div>
  );
}
