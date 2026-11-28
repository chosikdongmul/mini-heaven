// 맞춤법 교정: 글을 넣고 [검사하기] → 고친 곳을 글 안에 표시. 눌러서 하나씩 받아들이기·되돌리기, 복사·저장(실행 버튼 없음).
import { useEffect, useMemo, useState } from "react";
import { getApi, onBackendEvent } from "../../bridge";
import { t, tDynamic } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { toast } from "../../store";
import type { SpellChange } from "../../types";
import type { ToolOptionsProps } from "../index";

const MAX_CHARS = 20000;

interface Checked {
  source: string;
  changes: SpellChange[];
}

/** 화면을 옮겨 다녀와도 쓰던 글과 결과가 남게 */
let kept: { text: string; result: Checked | null; off: number[] } = { text: "", result: null, off: [] };

/** 목록에서 띄어 쓴 곳이 보이게: 공백을 교정 부호 '∨'로 (예: '저는' → '∨저는') */
const showSpaces = (s: string) => s.replace(/ /g, "∨");

/** 원문에 받아들인 것만 넣은 글 */
export function applyChanges(source: string, changes: SpellChange[], off: Set<number>): string {
  let out = "";
  let pos = 0;
  changes.forEach((c, i) => {
    out += source.slice(pos, c.start) + (off.has(i) ? c.before : c.after);
    pos = c.end;
  });
  return out + source.slice(pos);
}

export function SpellCheckOptions({ inputs, disabled }: ToolOptionsProps) {
  const file = inputs[0];
  const [text, setText] = useState(kept.text);
  const [result, setResult] = useState<Checked | null>(kept.result);
  const [off, setOff] = useState<Set<number>>(new Set(kept.off));
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    kept = { text, result, off: [...off] };
  }, [text, result, off]);

  useEffect(() => {
    if (!file) return;
    void getApi()
      .then((api) => api.read_text(file.path))
      .then((loaded) => {
        if (loaded === null) return;
        setText(loaded);
        setResult(null);
      });
  }, [file]);

  useEffect(
    () =>
      onBackendEvent((event) => {
        if (event.kind === "spell_progress") setProgress(event.payload);
      }),
    [],
  );

  const finalText = useMemo(() => (result ? applyChanges(result.source, result.changes, off) : text), [result, off, text]);
  const spaceCount = result?.changes.filter((c) => c.kind === "space").length ?? 0;
  const tooLong = text.length > MAX_CHARS;

  const check = async () => {
    setBusy(true);
    setMessage(null);
    setProgress(null);
    try {
      const r = await (await getApi()).spell_check(text);
      if (r.error) {
        if (r.error !== "canceled") setMessage(tDynamic(`spell.error.${r.error}`, { max: MAX_CHARS.toLocaleString() }, "spell.error.failed"));
        return;
      }
      setResult({ source: text, changes: r.changes ?? [] });
      setOff(new Set());
    } finally {
      setBusy(false);
      setProgress(null);
    }
  };

  const toggle = (i: number) =>
    setOff((prev) => {
      const next = new Set(prev);
      if (next.has(i)) next.delete(i);
      else next.add(i);
      return next;
    });

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(finalText);
      toast(t("spell.copied"));
    } catch {
      /* 복사가 막힌 환경이면 조용히 넘어간다 */
    }
  };

  const save = async () => {
    const r = await (await getApi()).spell_save(finalText, file?.path ?? null);
    toast(t("spell.saved", { name: r.path.split(/[\\/]/).pop() ?? "" }));
  };

  const editAgain = () => {
    setText(finalText);
    setResult(null);
  };

  if (result) {
    const pieces: React.ReactNode[] = [];
    let pos = 0;
    result.changes.forEach((c, i) => {
      pieces.push(result.source.slice(pos, c.start));
      const on = !off.has(i);
      pieces.push(
        <button
          key={i}
          className={`spell-mark ${on ? "on" : "off"}`}
          onClick={() => toggle(i)}
          title={t(on ? "spell.markOn" : "spell.markOff", { before: c.before, after: c.after })}
          aria-pressed={on}
          disabled={disabled}
          data-testid="spell-mark"
        >
          {on ? c.after : c.before}
        </button>,
      );
      pos = c.end;
    });
    pieces.push(result.source.slice(pos));

    return (
      <div className="spell" data-testid="spell-result">
        <div className="row spell-summary">
          <strong data-testid="spell-count">
            {result.changes.length
              ? t("spell.found", { n: result.changes.length, space: spaceCount, spell: result.changes.length - spaceCount })
              : t("spell.none")}
          </strong>
          <span className="spacer" />
          {result.changes.length > 0 && (
            <>
              <button className="btn ghost small" onClick={() => setOff(new Set())} disabled={disabled || off.size === 0}>
                {t("spell.acceptAll")}
              </button>
              <button
                className="btn ghost small"
                onClick={() => setOff(new Set(result.changes.map((_, i) => i)))}
                disabled={disabled || off.size === result.changes.length}
              >
                {t("spell.rejectAll")}
              </button>
            </>
          )}
        </div>
        {result.changes.length > 0 && <p className="muted small-hint">{t("spell.hint")}</p>}
        <div className="spell-doc" data-testid="spell-doc">
          {pieces}
        </div>
        {result.changes.length > 0 && (
          <ul className="spell-list" aria-label={t("spell.listLabel")}>
            {result.changes.map((c, i) => (
              <li key={i} className={off.has(i) ? "off" : ""}>
                <button className="spell-row" onClick={() => toggle(i)} aria-pressed={!off.has(i)} disabled={disabled}>
                  <span className={`spell-kind ${c.kind}`}>{t(c.kind === "space" ? "spell.kindSpace" : "spell.kindSpell")}</span>
                  <span className="spell-before">{showSpaces(c.before)}</span>
                  <Icon name="arrowRight" size={14} />
                  <span className="spell-after">{showSpaces(c.after)}</span>
                  <span className="spell-state">{t(off.has(i) ? "spell.stateOff" : "spell.stateOn")}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="row spell-actions">
          <button className="btn primary" onClick={() => void copy()} disabled={disabled} data-testid="spell-copy">
            <Icon name="file" size={16} />
            {t("spell.copy")}
          </button>
          <button className="btn" onClick={() => void save()} disabled={disabled} data-testid="spell-save">
            <Icon name="download" size={16} />
            {t("spell.save")}
          </button>
          <span className="spacer" />
          <button className="btn ghost" onClick={editAgain} disabled={disabled} data-testid="spell-edit">
            {t("spell.editAgain")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="spell">
      <textarea
        className="count-input spell-input"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={t("spell.placeholder")}
        aria-label={t("spell.placeholder")}
        disabled={disabled || busy}
        data-testid="spell-text"
      />
      <div className="row spell-actions">
        {busy ? (
          <>
            <span className="muted" data-testid="spell-busy">
              {progress && progress.total > 1 ? t("spell.progress", { done: progress.done, total: progress.total }) : t("spell.checking")}
            </span>
            <button className="btn ghost" onClick={() => void getApi().then((api) => api.spell_cancel())}>
              {t("spell.stop")}
            </button>
          </>
        ) : (
          <button className="btn primary" onClick={() => void check()} disabled={disabled || !text.trim() || tooLong} data-testid="spell-check">
            {t("spell.check")}
          </button>
        )}
        <span className="spacer" />
        <span className={`muted spell-len ${tooLong ? "over" : ""}`}>
          {t("spell.length", { n: text.length.toLocaleString(), max: MAX_CHARS.toLocaleString() })}
        </span>
      </div>
      {message && (
        <p className="note" data-testid="spell-message">
          {message}
        </p>
      )}
      <p className="muted small-hint">{t("spell.about")}</p>
    </div>
  );
}
