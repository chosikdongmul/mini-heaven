// 계산기: [일반 | 공학 | 퍼센트]. 일반·공학은 식 입력칸(키보드로도) + 단추판 + 계산 기록,
// 퍼센트는 네이버 퍼센트 계산기처럼 문장 안의 칸에 숫자를 넣으면 바로 답이 나온다.
import { useEffect, useRef, useState } from "react";
import { t } from "../../i18n";
import { toast } from "../../store";
import type { ToolOptionsProps } from "../index";
import {
  type AngleMode, type CalcError, applyPercent, change, evaluate, formatNumber, percentOf, readNumber, toggleSign, whatPercent,
} from "./calc";

type Mode = "basic" | "sci" | "percent";

interface Key {
  label: string;
  insert?: string;
  action?: "clear" | "back" | "sign" | "equals" | "angle";
  kind?: "num" | "op" | "fn" | "eq" | "util";
  aria?: string;
  testId?: string;
}

// 화면을 옮겨도 남게 모듈에 둔다(앱을 닫으면 사라짐)
const memory = {
  mode: "basic" as Mode,
  angle: "deg" as AngleMode,
  expr: "",
  ans: 0,
  history: [] as { expr: string; result: string; value: number }[],
  pct: {} as Record<string, string>,
};

const errorText = (e: CalcError) =>
  ({
    divzero: t("calc.error.divzero"),
    domain: t("calc.error.domain"),
    overflow: t("calc.error.overflow"),
    syntax: t("calc.error.syntax"),
    incomplete: t("calc.error.incomplete"),
  })[e];

async function copyValue(text: string) {
  try {
    await navigator.clipboard.writeText(text.replace(/,/g, ""));
    toast(t("calc.copied", { value: text }));
  } catch {
    /* 복사가 막힌 환경이면 조용히 넘어간다 */
  }
}

function basicKeys(): Key[][] {
  return [
    [
      { label: "C", action: "clear", kind: "util", aria: t("calc.key.clear"), testId: "calc-clear" },
      { label: "⌫", action: "back", kind: "util", aria: t("calc.key.back"), testId: "calc-back" },
      { label: "%", insert: "%", kind: "util", aria: t("calc.key.percent") },
      { label: "÷", insert: "÷", kind: "op" },
    ],
    [{ label: "7", insert: "7" }, { label: "8", insert: "8" }, { label: "9", insert: "9" }, { label: "×", insert: "×", kind: "op" }],
    [{ label: "4", insert: "4" }, { label: "5", insert: "5" }, { label: "6", insert: "6" }, { label: "−", insert: "−", kind: "op" }],
    [{ label: "1", insert: "1" }, { label: "2", insert: "2" }, { label: "3", insert: "3" }, { label: "+", insert: "+", kind: "op" }],
    [
      { label: "±", action: "sign", kind: "util", aria: t("calc.key.sign") },
      { label: "0", insert: "0" },
      { label: ".", insert: "." },
      { label: "=", action: "equals", kind: "eq", aria: t("calc.key.equals"), testId: "calc-equals" },
    ],
  ];
}

function sciKeys(angle: AngleMode): Key[][] {
  const fn = (label: string, insert: string, aria?: string): Key => ({ label, insert, kind: "fn", aria });
  return [
    [
      { label: angle === "deg" ? "DEG" : "RAD", action: "angle", kind: "fn", aria: t("calc.key.angle", { mode: angle === "deg" ? t("calc.angle.deg") : t("calc.angle.rad") }), testId: "calc-angle" },
      fn("sin", "sin("), fn("cos", "cos("), fn("tan", "tan("), fn("π", "π"),
    ],
    [fn("sin⁻¹", "asin("), fn("cos⁻¹", "acos("), fn("tan⁻¹", "atan("), fn("e", "e"), fn("Ans", "Ans", t("calc.key.ans"))],
    [fn("x²", "²"), fn("x³", "³"), fn("xʸ", "^"), fn("√", "√("), fn("∛", "cbrt(")],
    [fn("ln", "ln("), fn("log", "log("), fn("10ˣ", "10^"), fn("eˣ", "e^"), fn("n!", "!")],
    [fn("(", "("), fn(")", ")"), fn("|x|", "abs("), fn("EXP", "E", t("calc.key.exp")), fn("x⁻¹", "^(−1)", t("calc.key.inv"))],
  ];
}

// 결과 바로 뒤에 이것들을 누르면 결과에 이어서 계산한다(숫자·함수는 새로 시작)
const CONTINUES = /^[+−×÷^%!²³E]|^\^/;

function Calculator({ mode, disabled }: { mode: "basic" | "sci"; disabled: boolean }) {
  const [expr, setExprState] = useState(memory.expr);
  const [angle, setAngleState] = useState<AngleMode>(memory.angle);
  const [error, setError] = useState<CalcError | null>(null);
  const [fresh, setFreshState] = useState(false); // 방금 = 을 눌러 결과가 들어 있음
  const [history, setHistory] = useState(memory.history);
  const input = useRef<HTMLInputElement>(null);
  const caret = useRef<number | null>(null);
  // 단추를 빠르게 연달아 눌러도 앞 입력을 잃지 않게, 지금 값은 ref 로도 들고 있는다(state 는 다음 그리기 때 바뀜)
  const now = useRef({ expr: memory.expr, fresh: false });

  const setFresh = (v: boolean) => {
    now.current.fresh = v;
    setFreshState(v);
  };
  const setExpr = (v: string, at?: number) => {
    memory.expr = v;
    now.current.expr = v;
    setExprState(v);
    setError(null);
    caret.current = at ?? v.length;
  };
  const setAngle = (a: AngleMode) => {
    memory.angle = a;
    setAngleState(a);
  };

  // 단추로 넣은 뒤 커서를 넣은 자리 뒤에 둔다
  useEffect(() => {
    const el = input.current;
    if (el && caret.current !== null) {
      el.setSelectionRange(caret.current, caret.current);
      caret.current = null;
    }
  }, [expr]);

  const live = expr.trim() ? evaluate(expr, angle, memory.ans) : null;

  const equals = () => {
    const expr = now.current.expr;
    if (!expr.trim()) return;
    const r = evaluate(expr, angle, memory.ans);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    const shown = formatNumber(r.value);
    memory.ans = r.value;
    memory.history = [{ expr, result: shown, value: r.value }, ...memory.history].slice(0, 20);
    setHistory(memory.history);
    setExpr(formatNumber(r.value, false));
    setFresh(true);
    requestAnimationFrame(() => input.current?.select()); // 바로 숫자를 치면 새 계산, 연산자를 치면 이어서
  };

  const press = (k: Key) => {
    const el = input.current;
    const { expr, fresh } = now.current;
    // 입력칸이 아직 옛 값을 보이고 있으면(연달아 누름) 커서는 끝으로 본다
    const synced = el?.value === expr;
    const selStart = synced ? (el?.selectionStart ?? expr.length) : expr.length;
    const selEnd = synced ? (el?.selectionEnd ?? expr.length) : expr.length;
    if (k.action === "clear") {
      setExpr("");
      setFresh(false);
    } else if (k.action === "back") {
      const [s, e] = [selStart, selEnd];
      if (s !== e) setExpr(expr.slice(0, s) + expr.slice(e), s);
      else if (s > 0) setExpr(expr.slice(0, s - 1) + expr.slice(s), s - 1);
      setFresh(false);
    } else if (k.action === "sign") {
      setExpr(toggleSign(expr));
      setFresh(false);
    } else if (k.action === "equals") {
      equals();
      return;
    } else if (k.action === "angle") {
      setAngle(angle === "deg" ? "rad" : "deg");
    } else if (k.insert) {
      if (fresh && !CONTINUES.test(k.insert)) {
        setExpr(k.insert); // 결과 뒤에 숫자·함수를 누르면 새로 시작
      } else {
        const base = fresh ? expr.length : selStart;
        const end = fresh ? expr.length : selEnd;
        setExpr(expr.slice(0, base) + k.insert + expr.slice(end), base + k.insert.length);
      }
      setFresh(false);
    }
    el?.focus();
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" || (e.key === "=" && !e.shiftKey)) {
      e.preventDefault();
      equals();
    } else if (e.key === "Escape") {
      e.preventDefault();
      setExpr("");
      setFresh(false);
    } else if (now.current.fresh && /^[+\-*/^%]$/.test(e.key)) {
      // 결과가 골라진 상태에서 연산자를 치면 결과를 지우지 않고 이어서
      e.preventDefault();
      setExpr(now.current.expr + e.key.replace("*", "×").replace("/", "÷").replace("-", "−"));
      setFresh(false);
    }
  };

  const renderKey = (k: Key) => (
    <button
      key={k.label}
      className={`calc-key ${k.kind ?? "num"}`}
      onClick={() => press(k)}
      aria-label={k.aria}
      title={k.aria}
      disabled={disabled}
      data-testid={k.testId ?? `calc-key-${k.label}`}
    >
      {k.label}
    </button>
  );

  const previewText = error ? errorText(error) : live?.ok ? `= ${formatNumber(live.value)}` : live && live.error !== "incomplete" && live.error !== "syntax" ? errorText(live.error) : "";

  return (
    <div className="calc-body">
      <div className="calc-main">
        <div className={`calc-display ${error ? "has-error" : ""}`}>
          <input
            ref={input}
            className="calc-expr"
            value={expr}
            onChange={(e) => {
              setExprState(e.target.value);
              memory.expr = e.target.value;
              now.current.expr = e.target.value;
              caret.current = null;
              setError(null);
              setFresh(false);
            }}
            onKeyDown={onKeyDown}
            placeholder="0"
            aria-label={t("calc.expr")}
            inputMode="decimal"
            spellCheck={false}
            autoComplete="off"
            disabled={disabled}
            data-testid="calc-expr"
          />
          <div className="calc-preview" aria-live="polite">
            <span className={error ? "calc-error" : ""} data-testid="calc-preview">
              {previewText}
            </span>
            {live?.ok && !error && (
              <button className="link-btn" onClick={() => void copyValue(formatNumber(live.value))} disabled={disabled}>
                {t("calc.copy")}
              </button>
            )}
          </div>
        </div>
        <div className={`calc-pads ${mode === "sci" ? "with-sci" : ""}`}>
          {mode === "sci" && <div className="calc-keys sci">{sciKeys(angle).flat().map(renderKey)}</div>}
          <div className="calc-keys basic">{basicKeys().flat().map(renderKey)}</div>
        </div>
        <p className="muted small-hint">{t("calc.hint")}</p>
      </div>

      <aside className="calc-history" aria-label={t("calc.history")}>
        <div className="row calc-history-head">
          <h3>{t("calc.history")}</h3>
          {history.length > 0 && (
            <button
              className="link-btn"
              onClick={() => {
                memory.history = [];
                setHistory([]);
              }}
            >
              {t("calc.historyClear")}
            </button>
          )}
        </div>
        {history.length === 0 ? (
          <p className="muted small-hint">{t("calc.historyEmpty")}</p>
        ) : (
          <ul data-testid="calc-history">
            {history.map((h, i) => (
              <li key={`${i}-${h.expr}`}>
                <button
                  className="calc-history-item"
                  onClick={() => {
                    setExpr(fresh || !expr ? formatNumber(h.value, false) : expr + formatNumber(h.value, false));
                    setFresh(false);
                    input.current?.focus();
                  }}
                  title={t("calc.historyUse")}
                >
                  <span className="muted">{h.expr} =</span>
                  <strong>{h.result}</strong>
                </button>
              </li>
            ))}
          </ul>
        )}
      </aside>
    </div>
  );
}

// ---------- 퍼센트 계산기 ----------

function NumField({ id, label, disabled }: { id: string; label: string; disabled: boolean }) {
  const [v, setV] = useState(memory.pct[id] ?? "");
  const bad = v.trim() !== "" && readNumber(v) === null;
  return (
    <input
      className="calc-pct-input"
      value={v}
      onChange={(e) => {
        memory.pct[id] = e.target.value;
        setV(e.target.value);
        window.dispatchEvent(new Event("calc-pct"));
      }}
      onBlur={() => {
        // 숫자만 적었으면 칸을 떠날 때 쉼표를 넣어 읽기 쉽게(식은 그대로 둔다)
        const n = readNumber(v);
        if (n !== null && /^[\d,.\s-]+$/.test(v) && formatNumber(n) !== v) {
          memory.pct[id] = formatNumber(n);
          setV(formatNumber(n));
        }
      }}
      inputMode="decimal"
      aria-label={label}
      aria-invalid={bad}
      autoComplete="off"
      disabled={disabled}
      data-testid={`pct-${id}`}
    />
  );
}

function Answer({ value, detail, testId, disabled }: { value: string | null; detail?: string; testId: string; disabled: boolean }) {
  return (
    <div className="calc-pct-answer">
      <div className="row">
        <strong data-testid={testId}>{value ?? "—"}</strong>
        {value && (
          <button className="link-btn" onClick={() => void copyValue(value.replace(/%$/, ""))} disabled={disabled}>
            {t("calc.copy")}
          </button>
        )}
      </div>
      {detail && <p className="muted small-hint">{detail}</p>}
    </div>
  );
}

function PercentCalculator({ disabled }: { disabled: boolean }) {
  const [, redraw] = useState(0);
  const [up, setUp] = useState(memory.pct.up !== "down");
  useEffect(() => {
    const on = () => redraw((n) => n + 1);
    window.addEventListener("calc-pct", on);
    return () => window.removeEventListener("calc-pct", on);
  }, []);
  const n = (id: string) => readNumber(memory.pct[id] ?? "");
  const A = t("calc.pct.a");
  const B = t("calc.pct.b");

  const [a1, b1] = [n("of-a"), n("of-b")];
  const r1 = a1 !== null && b1 !== null ? formatNumber(percentOf(a1, b1)) : null;

  const [a2, b2] = [n("what-a"), n("what-b")];
  const w2 = a2 !== null && b2 !== null ? whatPercent(a2, b2) : undefined;
  const r2 = w2 === undefined || w2 === null ? null : `${formatNumber(w2)}%`;

  const [a3, b3] = [n("chg-a"), n("chg-b")];
  const c3 = a3 !== null && b3 !== null ? change(a3, b3) : null;
  const r3 = !c3 || c3.rate === null ? null : c3.rate === 0 ? t("calc.pct.same") : t(c3.rate > 0 ? "calc.pct.up" : "calc.pct.down", { n: formatNumber(Math.abs(c3.rate)) });
  const d3 = c3 ? (c3.rate === null ? t("calc.pct.fromZero") : t("calc.pct.diff", { n: (c3.diff > 0 ? "+" : "") + formatNumber(c3.diff) })) : undefined;

  const [a4, b4] = [n("app-a"), n("app-b")];
  const c4 = a4 !== null && b4 !== null ? applyPercent(a4, b4, up) : null;

  return (
    <div className="calc-pct">
      <section className="calc-pct-card">
        <h3>{t("calc.pct.of.title")}</h3>
        <div className="calc-pct-sentence">
          <NumField id="of-a" label={A} disabled={disabled} />
          <span>{t("calc.pct.of.mid")}</span>
          <NumField id="of-b" label={B} disabled={disabled} />
          <span>{t("calc.pct.of.end")}</span>
        </div>
        <Answer value={r1} testId="pct-of-answer" disabled={disabled} />
      </section>

      <section className="calc-pct-card">
        <h3>{t("calc.pct.what.title")}</h3>
        <div className="calc-pct-sentence">
          <NumField id="what-a" label={A} disabled={disabled} />
          <span>{t("calc.pct.what.mid")}</span>
          <NumField id="what-b" label={B} disabled={disabled} />
          <span>{t("calc.pct.what.end")}</span>
        </div>
        <Answer value={r2} detail={w2 === null ? t("calc.pct.whatZero") : undefined} testId="pct-what-answer" disabled={disabled} />
      </section>

      <section className="calc-pct-card">
        <h3>{t("calc.pct.change.title")}</h3>
        <div className="calc-pct-sentence">
          <NumField id="chg-a" label={A} disabled={disabled} />
          <span>{t("calc.pct.change.mid")}</span>
          <NumField id="chg-b" label={B} disabled={disabled} />
          <span>{t("calc.pct.change.end")}</span>
        </div>
        <Answer value={r3} detail={d3} testId="pct-change-answer" disabled={disabled} />
      </section>

      <section className="calc-pct-card">
        <h3>{t("calc.pct.apply.title")}</h3>
        <div className="calc-pct-sentence">
          <NumField id="app-a" label={A} disabled={disabled} />
          <span>{t("calc.pct.apply.mid")}</span>
          <NumField id="app-b" label={B} disabled={disabled} />
          <span>%</span>
          <div className="segmented" role="radiogroup" aria-label={t("calc.pct.apply.dir")}>
            {[true, false].map((u) => (
              <button
                key={String(u)}
                role="radio"
                aria-checked={up === u}
                className={up === u ? "on" : ""}
                onClick={() => {
                  memory.pct.up = u ? "up" : "down";
                  setUp(u);
                }}
                disabled={disabled}
                data-testid={`pct-app-${u ? "up" : "down"}`}
              >
                {t(u ? "calc.pct.apply.up" : "calc.pct.apply.down")}
              </button>
            ))}
          </div>
          <span>{t("calc.pct.apply.end")}</span>
        </div>
        <Answer
          value={c4 ? formatNumber(c4.result) : null}
          detail={c4 ? t(up ? "calc.pct.apply.amountUp" : "calc.pct.apply.amountDown", { n: formatNumber(Math.abs(c4.amount)) }) : undefined}
          testId="pct-apply-answer"
          disabled={disabled}
        />
      </section>
      <p className="muted small-hint calc-pct-note">{t("calc.pct.note")}</p>
    </div>
  );
}

export function CalculatorOptions({ disabled }: ToolOptionsProps) {
  const [mode, setModeState] = useState<Mode>(memory.mode);
  const setMode = (m: Mode) => {
    memory.mode = m;
    setModeState(m);
  };
  const labels: Record<Mode, string> = { basic: t("calc.mode.basic"), sci: t("calc.mode.sci"), percent: t("calc.mode.percent") };

  return (
    <div className="calc">
      <div className="segmented calc-modes" role="tablist" aria-label={t("calc.modes")}>
        {(["basic", "sci", "percent"] as Mode[]).map((m) => (
          <button key={m} role="tab" aria-selected={mode === m} className={mode === m ? "on" : ""} onClick={() => setMode(m)} data-testid={`calc-mode-${m}`}>
            {labels[m]}
          </button>
        ))}
      </div>
      {mode === "percent" ? <PercentCalculator disabled={disabled} /> : <Calculator key={mode} mode={mode} disabled={disabled} />}
    </div>
  );
}
