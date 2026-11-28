// 단위 변환: 값과 단위를 고르면 같은 종류의 모든 단위로 바로 보여 준다(실행 버튼 없음).
import { useMemo, useState } from "react";
import { t, tDynamic } from "../../i18n";
import { toast } from "../../store";
import type { ToolOptionsProps } from "../index";
import { CATEGORIES, convert, formatNumber, parseNumber, splitDuration } from "./units";

export function UnitConvertOptions({ disabled }: ToolOptionsProps) {
  const [catId, setCatId] = useState(CATEGORIES[0].id);
  const cat = CATEGORIES.find((c) => c.id === catId)!;
  const [from, setFrom] = useState(cat.start);
  const [text, setText] = useState("1");
  const value = parseNumber(text);

  const pickCategory = (id: string) => {
    const next = CATEGORIES.find((c) => c.id === id)!;
    setCatId(id);
    setFrom(next.start);
  };

  const rows = useMemo(
    () => (value === null ? [] : cat.units.map((u) => ({ id: u.id, value: convert(cat, value, from, u.id) }))),
    [cat, value, from],
  );
  const duration =
    cat.id === "time" && value !== null
      ? splitDuration(convert(cat, value, from, "s"))
          .map(([n, id]) => t("unit.durationPart", { n: n.toLocaleString(), unit: tDynamic(`unit.${id}`) }))
          .join(" ")
      : "";

  const copy = async (v: string) => {
    try {
      await navigator.clipboard.writeText(v.replace(/,/g, ""));
      toast(t("unit.copied", { value: v }));
    } catch {
      /* 복사가 막힌 환경이면 조용히 넘어간다 */
    }
  };

  return (
    <div className="unit-convert">
      <div className="chip-row" role="radiogroup" aria-label={t("unit.category")}>
        {CATEGORIES.map((c) => (
          <button
            key={c.id}
            role="radio"
            aria-checked={c.id === catId}
            className={`chip ${c.id === catId ? "on" : ""}`}
            onClick={() => pickCategory(c.id)}
            disabled={disabled}
            data-testid={`unitcat-${c.id}`}
          >
            {tDynamic(`unitcat.${c.id}`)}
          </button>
        ))}
      </div>
      <div className="row unit-input-row">
        <input
          type="text"
          inputMode="decimal"
          className="unit-value"
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label={t("unit.value")}
          aria-invalid={value === null}
          disabled={disabled}
          data-testid="unit-value"
        />
        <select value={from} onChange={(e) => setFrom(e.target.value)} aria-label={t("unit.from")} disabled={disabled} data-testid="unit-from">
          {cat.units.map((u) => (
            <option key={u.id} value={u.id}>
              {tDynamic(`unit.${u.id}`)}
            </option>
          ))}
        </select>
      </div>
      {value === null ? (
        <p className="muted">{t("unit.badNumber")}</p>
      ) : (
        <table className="engine-table unit-table" data-testid="unit-table">
          <tbody>
            {rows.map((r) => {
              const shown = formatNumber(r.value);
              return (
                <tr key={r.id} className={r.id === from ? "current" : ""} data-unit={r.id}>
                  <td className="unit-result">{shown}</td>
                  <td>{tDynamic(`unit.${r.id}`)}</td>
                  <td className="unit-copy">
                    <button className="link-btn" onClick={() => void copy(shown)} aria-label={t("unit.copy", { value: shown })}>
                      {t("unit.copyShort")}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {duration && (
        <p className="muted" data-testid="unit-duration">
          {t("unit.duration", { text: duration })}
        </p>
      )}
      <p className="muted unit-note">{tDynamic(`unitnote.${cat.id}`)}</p>
    </div>
  );
}
