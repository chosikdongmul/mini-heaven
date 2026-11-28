// 글자 수 세기: 붙여 넣거나 TXT 파일을 넣으면 바로 센다(실행 버튼 없음).
import { useEffect, useMemo, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import type { ToolOptionsProps } from "../index";

export interface Counts {
  withSpaces: number;
  withoutSpaces: number;
  words: number;
  lines: number;
  utf8: number;
  cp949: number;
  manuscript: number;
}

/** 200자 원고지: 문단마다 첫 칸을 비우고, 한 줄 20칸, 한 장 10줄로 센다(대략). */
export function countText(text: string): Counts {
  const chars = [...text.replace(/\r\n/g, "\n")];
  const visible = chars.filter((c) => c !== "\n");
  const paragraphs = text.replace(/\r\n/g, "\n").split("\n").filter((p) => p.trim());
  const rows = paragraphs.reduce((sum, p) => sum + Math.ceil((1 + [...p].length) / 20), 0);
  return {
    withSpaces: visible.length,
    withoutSpaces: visible.filter((c) => !/\s/.test(c)).length,
    words: text.trim() ? text.trim().split(/\s+/).length : 0,
    lines: text ? text.replace(/\r\n/g, "\n").split("\n").length : 0,
    utf8: new TextEncoder().encode(text).length,
    cp949: chars.reduce((sum, c) => sum + (c.codePointAt(0)! < 0x80 ? 1 : 2), 0),
    manuscript: Math.ceil((rows / 10) * 10) / 10,
  };
}

export function TextCountOptions({ inputs, disabled }: ToolOptionsProps) {
  const [text, setText] = useState("");
  const file = inputs[0];

  useEffect(() => {
    if (!file) return;
    void getApi()
      .then((api) => api.read_text(file.path))
      .then((loaded) => loaded !== null && setText(loaded));
  }, [file]);

  const c = useMemo(() => countText(text), [text]);
  const rows: [string, string][] = [
    [t("count.withSpaces"), c.withSpaces.toLocaleString()],
    [t("count.withoutSpaces"), c.withoutSpaces.toLocaleString()],
    [t("count.words"), c.words.toLocaleString()],
    [t("count.lines"), c.lines.toLocaleString()],
    [t("count.cp949"), t("count.bytes", { n: c.cp949.toLocaleString() })],
    [t("count.utf8"), t("count.bytes", { n: c.utf8.toLocaleString() })],
    [t("count.manuscript"), t("count.sheets", { n: c.manuscript })],
  ];
  return (
    <div className="text-count">
      <textarea
        className="count-input"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={t("count.placeholder")}
        disabled={disabled}
        aria-label={t("count.placeholder")}
        data-testid="count-input"
      />
      <table className="engine-table count-table" data-testid="count-table">
        <tbody>
          {rows.map(([label, value]) => (
            <tr key={label}>
              <td>{label}</td>
              <td className="count-value">{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
