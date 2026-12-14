// 엑셀 비교: 시트를 고르고, 원래 파일과 바뀐 파일을 표 두 개로 나란히(같은 행끼리 맞춰) 보여 준다.
// 두 표는 함께 스크롤된다. 한쪽에만 있는 행은 반대쪽에 빈 줄(빗금)을 넣어 줄 위치를 맞춘다.
// 행이 많아도 느려지지 않게 보이는 부분만 그린다(행 높이가 고정이라 위치를 계산할 수 있다).
import { useEffect, useMemo, useRef, useState, type UIEvent } from "react";
import { t } from "../../i18n";
import type { DiffGridRow, DiffSheet } from "../../types";

const ROW_H = 26;
const HEAD_H = 26;
const PANE_H = 440;
const OVERSCAN = 12;
const SAMPLE = 3000; // 열 너비를 정할 때 살펴볼 행 수

type Side = "a" | "b";

export function colName(index: number): string {
  let n = index + 1;
  let s = "";
  while (n > 0) {
    const r = (n - 1) % 26;
    s = String.fromCharCode(65 + r) + s;
    n = Math.floor((n - 1) / 26);
  }
  return s;
}

const isDiff = (r: DiffGridRow) => r.t === "change" || r.t === "add" || r.t === "del";

/** '다른 곳만 보기'면 같은 행을 빼고 그 자리에 '같은 행 N개'를 넣는다. */
export function visibleRows(grid: DiffGridRow[], onlyDiff: boolean): DiffGridRow[] {
  const out: DiffGridRow[] = [];
  let hidden = 0;
  const flush = () => {
    if (!hidden) return;
    const last = out[out.length - 1];
    if (last?.t === "skip") last.count = (last.count ?? 0) + hidden;
    else out.push({ t: "skip", count: hidden });
    hidden = 0;
  };
  for (const r of grid) {
    if (r.t === "skip" || (onlyDiff && r.t === "same")) {
      hidden += r.t === "skip" ? (r.count ?? 0) : 1;
      continue;
    }
    flush();
    out.push(r);
  }
  flush();
  return out;
}

/** 바로 이어진 다른 행들을 한 묶음으로: 각 묶음이 시작하는 줄 번호(0부터). */
export function blockStarts(rows: DiffGridRow[]): number[] {
  const starts: number[] = [];
  rows.forEach((r, i) => {
    if (isDiff(r) && (i === 0 || !isDiff(rows[i - 1]))) starts.push(i);
  });
  return starts;
}

function textWidth(s: string): number {
  let w = 0;
  for (const ch of s) w += (ch.codePointAt(0) ?? 0) > 0x1100 ? 13.5 : 8.4;
  return w;
}

function columnWidths(grid: DiffGridRow[], cols: number): number[] {
  const widths = Array.from({ length: cols }, () => 0);
  const step = Math.max(1, Math.floor(grid.length / SAMPLE));
  for (let i = 0; i < grid.length; i += step) {
    const r = grid[i];
    for (const cells of [r.c, r.ca, r.cb]) {
      cells?.forEach((v, c) => {
        if (c < cols) widths[c] = Math.max(widths[c], textWidth(v));
      });
    }
  }
  return widths.map((w) => Math.round(Math.min(260, Math.max(56, w + 24))));
}

function sheetBadge(s: DiffSheet): string {
  if (s.status === "added") return t("diff.badgeAdded");
  if (s.status === "removed") return t("diff.badgeRemoved");
  if (s.status === "same") return t("diff.badgeSame");
  return t("diff.badgeCount", { count: (s.count ?? 0).toLocaleString() });
}

interface PaneProps {
  side: Side;
  name: string;
  rows: DiffGridRow[];
  widths: number[];
  noW: number;
  start: number;
  end: number;
  current: Set<number>;
  paneRef: React.RefObject<HTMLDivElement | null>;
  onScroll: (e: UIEvent<HTMLDivElement>) => void;
}

function Pane({ side, name, rows, widths, noW, start, end, current, paneRef, onScroll }: PaneProps) {
  const total = noW + widths.reduce((a, b) => a + b, 0);
  const shown = [];
  for (let i = start; i < end; i++) {
    const r = rows[i];
    const cur = current.has(i) ? " xd-cur" : "";
    if (r.t === "skip" || r.t === "more") {
      shown.push(
        <div key={i} className={`xd-row xd-skip${cur}`} data-row={r.t}>
          <span className="xd-no" style={{ width: noW }} />
          <span className="xd-skip-text" style={{ left: noW }}>
            {r.t === "more" ? t("diff.tooMany") : t("diff.sameRows", { count: (r.count ?? 0).toLocaleString() })}
          </span>
        </div>,
      );
      continue;
    }
    const missing = (side === "a" && r.t === "add") || (side === "b" && r.t === "del");
    if (missing) {
      shown.push(
        <div key={i} className={`xd-row xd-gap${cur}`} data-row="gap">
          <span className="xd-no" style={{ width: noW }} />
        </div>,
      );
      continue;
    }
    const cells = r.t === "same" ? (r.c ?? []) : ((side === "a" ? r.ca : r.cb) ?? []);
    const changed = new Set(r.d ?? []);
    shown.push(
      <div key={i} className={`xd-row xd-${r.t}${cur}`} data-row={r.t}>
        <span className="xd-no" style={{ width: noW }}>
          {side === "a" ? r.a : r.b}
        </span>
        {widths.map((w, c) => (
          <span
            key={c}
            className={changed.has(c) ? "xd-c xd-d" : "xd-c"}
            style={{ width: w }}
            title={cells[c] || undefined}
            data-col={colName(c)}
          >
            {cells[c] ?? ""}
          </span>
        ))}
      </div>,
    );
  }
  return (
    <div className="xd-side">
      <div className="xd-caption" title={name}>
        {t(side === "a" ? "diff.original" : "diff.changed", { name })}
      </div>
      <div
        className={`xd-pane xd-pane-${side}`}
        ref={paneRef}
        onScroll={onScroll}
        tabIndex={0}
        aria-label={name}
        data-hscroll
        data-testid={`xd-pane-${side}`}
        style={{ maxHeight: PANE_H }}
      >
        <div className="xd-inner" style={{ width: total, height: HEAD_H + rows.length * ROW_H }}>
          <div className="xd-head" style={{ height: HEAD_H }}>
            <span className="xd-no" style={{ width: noW }} />
            {widths.map((w, c) => (
              <span key={c} className="xd-c" style={{ width: w }}>
                {colName(c)}
              </span>
            ))}
          </div>
          <div className="xd-rows" style={{ top: HEAD_H + start * ROW_H }}>
            {shown}
          </div>
        </div>
      </div>
    </div>
  );
}

export function SheetDiff({ sheets, names }: { sheets: DiffSheet[]; names: string[] }) {
  const firstDiff = Math.max(0, sheets.findIndex((s) => s.status !== "same"));
  const [pick, setPick] = useState(firstDiff);
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [cur, setCur] = useState(-1);
  const [top, setTop] = useState(0);
  const refA = useRef<HTMLDivElement>(null);
  const refB = useRef<HTMLDivElement>(null);
  const sheet = sheets[Math.min(pick, sheets.length - 1)];

  const grid = useMemo(() => sheet?.grid ?? [], [sheet]);
  const rows = useMemo(() => visibleRows(grid, onlyDiff), [grid, onlyDiff]);
  const starts = useMemo(() => blockStarts(rows), [rows]);
  const cols = sheet?.cols ?? 0;
  const widths = useMemo(() => columnWidths(grid, cols), [grid, cols]);
  const noW = useMemo(() => {
    const last = grid.reduce((m, r) => Math.max(m, r.a ?? 0, r.b ?? 0), 0);
    return Math.max(44, String(last).length * 8 + 20);
  }, [grid]);

  const scrollTo = (y: number, x?: number) => {
    for (const el of [refA.current, refB.current]) {
      if (!el) continue;
      el.scrollTop = y;
      if (x !== undefined) el.scrollLeft = x;
    }
    setTop(y);
  };

  // 시트나 보기 방식을 바꾸면 맨 위부터
  useEffect(() => {
    setCur(-1);
    scrollTo(0, 0);
  }, [sheet, onlyDiff]);

  const onScroll = (side: Side) => (e: UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    const other = side === "a" ? refB.current : refA.current;
    if (other) {
      if (other.scrollTop !== el.scrollTop) other.scrollTop = el.scrollTop;
      if (other.scrollLeft !== el.scrollLeft) other.scrollLeft = el.scrollLeft;
    }
    setTop(el.scrollTop);
  };

  const go = (block: number) => {
    if (block < 0 || block >= starts.length) return;
    setCur(block);
    scrollTo(Math.max(0, starts[block] * ROW_H - PANE_H / 3));
  };

  const current = useMemo(() => {
    const set = new Set<number>();
    if (cur < 0 || cur >= starts.length) return set;
    for (let i = starts[cur]; i < rows.length && isDiff(rows[i]); i++) set.add(i);
    return set;
  }, [cur, starts, rows]);

  if (!sheet) return null;
  const start = Math.max(0, Math.floor(top / ROW_H) - OVERSCAN);
  const end = Math.min(rows.length, start + Math.ceil(PANE_H / ROW_H) + OVERSCAN * 2);
  const pane = { rows, widths, noW, start, end, current };

  return (
    <div className="xd" data-testid="xd">
      {sheets.length > 1 && (
        <div className="segmented xd-tabs" role="tablist" aria-label={t("diff.sheets")} data-testid="xd-tabs">
          {sheets.map((s, i) => (
            <button
              key={s.name}
              role="tab"
              aria-selected={i === pick}
              className={i === pick ? "on" : ""}
              onClick={() => setPick(i)}
              data-sheet={s.name}
            >
              {s.name}
              <span className={`xd-badge xd-badge-${s.status}`}>{sheetBadge(s)}</span>
            </button>
          ))}
        </div>
      )}
      <div className="row xd-bar">
        <span className="xd-title" data-testid="xd-sheet-summary">
          {sheet.status === "added"
            ? t("diff.sheetAdded", { name: sheet.name })
            : sheet.status === "removed"
              ? t("diff.sheetRemoved", { name: sheet.name })
              : sheet.status === "same"
                ? t("diff.sheetSame", { name: sheet.name })
                : t("diff.sheetChanged", { name: sheet.name, count: (sheet.count ?? 0).toLocaleString() })}
        </span>
        <span className="xd-spacer" />
        <label className="xd-only">
          <button
            role="switch"
            aria-checked={onlyDiff}
            className={`switch ${onlyDiff ? "on" : ""}`}
            onClick={() => setOnlyDiff(!onlyDiff)}
            disabled={starts.length === 0 && !onlyDiff}
            data-testid="xd-only"
          >
            <span />
          </button>
          {t("diff.onlyDiff")}
        </label>
        <button className="btn small" onClick={() => go(cur < 0 ? starts.length - 1 : cur - 1)} disabled={cur === 0 || starts.length === 0} data-testid="xd-prev">
          {t("diff.prev")}
        </button>
        <button className="btn small" onClick={() => go(cur + 1)} disabled={cur >= starts.length - 1} data-testid="xd-next">
          {t("diff.next")}
        </button>
        {starts.length > 0 && (
          <span className="muted xd-pos" data-testid="xd-pos">
            {cur < 0 ? t("diff.blocks", { count: starts.length }) : t("diff.blockPos", { n: cur + 1, count: starts.length })}
          </span>
        )}
      </div>
      {(sheet.folded || sheet.cols_cut) && (
        <p className="muted xd-note">
          {sheet.folded && t("diff.folded")} {sheet.cols_cut && t("diff.colsCut", { count: cols })}
        </p>
      )}
      {rows.length === 0 ? (
        <p className="muted">{t("diff.emptySheet")}</p>
      ) : (
        <div className="xd-panes">
          <Pane side="a" name={names[0]} paneRef={refA} onScroll={onScroll("a")} {...pane} />
          <Pane side="b" name={names[1]} paneRef={refB} onScroll={onScroll("b")} {...pane} />
        </div>
      )}
      <div className="row xd-legend muted">
        <span className="xd-key xd-key-row" /> {t("diff.legendRow")}
        <span className="xd-key xd-key-change" /> {t("diff.legendChange")}
        <span className="xd-key xd-key-add" /> {t("diff.legendAdd")}
        <span className="xd-key xd-key-del" /> {t("diff.legendDel")}
        <span className="xd-key xd-key-gap" /> {t("diff.legendGap")}
      </div>
    </div>
  );
}
