// 매니페스트의 options 로 옵션 화면을 만든다. 자주 쓰는 것만 보이고 advanced 는 "고급 설정"에 접어 둔다.
// 도구만의 화면이 필요하면 src/tools/<tool_id>/Options.tsx 를 만들어 src/tools/index.ts 에 등록한다.
import { useEffect, useState } from "react";
import { t } from "../i18n";
import type { OptionDef } from "../types";
import { Icon } from "./Icon";

interface Props {
  options: OptionDef[];
  values: Record<string, unknown>;
  onChange: (key: string, value: unknown) => void;
  disabled?: boolean;
}

const matches = (cond: Record<string, string[]>, values: Record<string, unknown>) =>
  Object.entries(cond).every(([key, allowed]) => allowed.includes(String(values[key])));

/** 글자 칸에 들어갈 수 없는 글자를 뺀다(붙여 넣기·형식 바꾸기 포함). 예: ZIP 암호는 한글을 못 쓴다. */
export function cleanText(opt: OptionDef, value: string, values: Record<string, unknown>): string {
  let out = value;
  if (opt.strip) out = [...out].filter((ch) => !opt.strip!.includes(ch)).join("");
  if (opt.ascii_when && matches(opt.ascii_when, values)) out = out.replace(/[^ -~]/g, "");
  return out;
}

function Field({ opt, value, values, onChange, disabled }: {
  opt: OptionDef;
  value: unknown;
  values: Record<string, unknown>;
  onChange: (v: unknown) => void;
  disabled?: boolean;
}) {
  const id = `opt-${opt.id}`;
  switch (opt.type) {
    case "select":
      return opt.choices!.length <= 4 ? (
        <div className="segmented" role="radiogroup" aria-label={opt.label}>
          {opt.choices!.map((c) => (
            <button
              key={c.value}
              role="radio"
              aria-checked={value === c.value}
              className={value === c.value ? "on" : ""}
              onClick={() => onChange(c.value)}
              disabled={disabled}
            >
              {c.label}
            </button>
          ))}
        </div>
      ) : (
        <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
          {opt.choices!.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
      );
    case "number":
      return (
        <span className="number-field">
          <input
            id={id}
            type="number"
            value={value === undefined || value === null ? "" : String(value)}
            min={opt.min}
            max={opt.max}
            step={opt.step ?? 1}
            onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
            disabled={disabled}
            data-testid={id}
          />
          {opt.unit && <span className="muted">{opt.unit}</span>}
        </span>
      );
    case "toggle":
      return (
        <button
          role="switch"
          aria-checked={!!value}
          className={`switch ${value ? "on" : ""}`}
          onClick={() => onChange(!value)}
          disabled={disabled}
          aria-label={opt.label}
        >
          <span />
        </button>
      );
    default:
      return (
        <input
          id={id}
          type={opt.secret ? "password" : "text"}
          autoComplete="off"
          value={String(value ?? "")}
          onChange={(e) => onChange(cleanText(opt, e.target.value, values))}
          disabled={disabled}
          data-testid={id}
        />
      );
  }
}

function Rows({ list, values, onChange, disabled }: Props & { list: OptionDef[] }) {
  return (
    <div className="option-rows">
      {list.map((opt) => (
        <div className="option-row" key={opt.id}>
          <label htmlFor={`opt-${opt.id}`} className="option-label">
            {opt.label}
            {opt.help && <span className="muted option-help">{opt.help}</span>}
          </label>
          <Field opt={opt} value={values[opt.id]} values={values} onChange={(v) => onChange(opt.id, v)} disabled={disabled} />
        </div>
      ))}
    </div>
  );
}

/** when 조건에 맞는지. 구간(segments)처럼 도구 전용 화면이 그리는 옵션은 공통 화면에 넣지 않는다. */
export function isVisible(opt: OptionDef, values: Record<string, unknown>): boolean {
  if (opt.hidden || ["segments", "pages", "image", "box", "rects"].includes(opt.type)) return false;
  return matches(opt.when ?? {}, values);
}

export function OptionsForm(props: Props) {
  const [showAdvanced, setShowAdvanced] = useState(false);
  // 다른 옵션을 바꿔 규칙이 달라지면(예: 7Z → ZIP) 이미 적은 글자도 다시 거른다
  const { options, values, onChange } = props;
  useEffect(() => {
    for (const opt of options) {
      const v = values[opt.id];
      if (typeof v === "string" && (opt.strip || opt.ascii_when)) {
        const c = cleanText(opt, v, values);
        if (c !== v) onChange(opt.id, c);
      }
    }
  }, [options, values, onChange]);
  const shown = props.options.filter((o) => isVisible(o, props.values));
  const basic = shown.filter((o) => !o.advanced);
  const advanced = shown.filter((o) => o.advanced);
  if (!shown.length) return <p className="muted">{t("tool.noOptions")}</p>;
  return (
    <>
      <Rows {...props} list={basic} />
      {advanced.length > 0 && (
        <div className="advanced">
          <button className="link-btn" aria-expanded={showAdvanced} onClick={() => setShowAdvanced(!showAdvanced)}>
            <Icon name="chevron" size={16} className={`chev ${showAdvanced ? "open" : ""}`} />
            {t("tool.advanced")}
          </button>
          {showAdvanced && <Rows {...props} list={advanced} />}
        </div>
      )}
    </>
  );
}
