// 파일 비교: 파일 2개를 넣으면 바로 다른 점을 보여 준다. 실행하면 비교 결과를 파일로 남긴다.
import { Fragment, useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t, tDynamic } from "../../i18n";
import { OptionsForm } from "../../shell/OptionsForm";
import type { DiffResult, DiffSegment, DiffTextRow } from "../../types";
import type { ToolOptionsProps } from "../index";

function Segments({ parts, cls }: { parts: DiffSegment[]; cls: string }) {
  return (
    <>
      {parts.map(([text, changed], i) =>
        changed ? (
          <span key={i} className={cls}>
            {text}
          </span>
        ) : (
          <Fragment key={i}>{text}</Fragment>
        ),
      )}
    </>
  );
}

function TextRow({ r }: { r: DiffTextRow }) {
  if (r.t === "skip")
    return (
      <tr className="diff-skip">
        <td colSpan={4}>{t("diff.sameLines", { count: (r.count ?? 0).toLocaleString() })}</td>
      </tr>
    );
  if (r.t === "more")
    return (
      <tr className="diff-skip">
        <td colSpan={4}>{t("diff.tooMany")}</td>
      </tr>
    );
  return (
    <tr className={`diff-${r.t}`} data-row={r.t}>
      <td className="diff-no">{r.a ?? ""}</td>
      <td className="diff-a">
        {r.t === "change" ? <Segments parts={r.sa ?? []} cls="diff-del-mark" /> : r.t === "add" ? "" : r.text}
      </td>
      <td className="diff-no">{r.b ?? ""}</td>
      <td className="diff-b">
        {r.t === "change" ? <Segments parts={r.sb ?? []} cls="diff-add-mark" /> : r.t === "del" ? "" : r.text}
      </td>
    </tr>
  );
}

export function FileDiffOptions(props: ToolOptionsProps) {
  const { inputs, values, onChange } = props;
  const [result, setResult] = useState<DiffResult | null>(null);
  const [loading, setLoading] = useState(false);
  const paths = inputs.map((f) => f.path);
  const key = JSON.stringify([paths, values.swap, values.ignore_space]);

  useEffect(() => {
    setResult(null);
    if (paths.length !== 2) return;
    let alive = true;
    setLoading(true);
    void getApi()
      .then((api) => api.diff_preview(paths, { swap: !!values.swap, ignore_space: !!values.ignore_space }))
      .then((r) => alive && setResult(r))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const names = result?.names ?? (values.swap ? [...inputs].reverse() : inputs).map((f) => f.name);

  return (
    <>
      {inputs.length !== 2 ? (
        <p className="muted">{t("diff.needTwo", { count: inputs.length })}</p>
      ) : (
        <div className="row diff-files">
          <span className="diff-file diff-a-label" data-testid="diff-a">
            {t("diff.original", { name: names[0] })}
          </span>
          <button className="btn small" onClick={() => onChange("swap", !values.swap)} disabled={props.disabled} data-testid="diff-swap">
            {t("diff.swap")}
          </button>
          <span className="diff-file diff-b-label" data-testid="diff-b">
            {t("diff.changed", { name: names[1] })}
          </span>
        </div>
      )}
      <OptionsForm options={props.tool.options} values={values} onChange={onChange} disabled={props.disabled} />
      {loading && <p className="muted">{t("diff.comparing")}</p>}
      {result?.error && (
        <p className="error-text" data-testid="diff-error">
          {tDynamic(`error.${result.error}.title`, result.params ?? {}, "error.unexpected.title")}
          {" — "}
          {tDynamic(`error.${result.error}.hint`, result.params ?? {}, "error.unexpected.hint")}
        </p>
      )}
      {result && !result.error && result.same && (
        <p className="diff-same" data-testid="diff-same">
          {t("diff.same")}
        </p>
      )}
      {result?.kind === "text" && !result.same && result.stats && (
        <div className="diff-view" data-testid="diff-view">
          <p className="muted" data-testid="diff-summary">
            {t("diff.textSummary", {
              changed: result.stats.changed.toLocaleString(),
              added: result.stats.added.toLocaleString(),
              removed: result.stats.removed.toLocaleString(),
            })}
          </p>
          <div className="diff-scroll">
            <table className="diff-table">
              <colgroup>
                <col className="diff-col-no" />
                <col />
                <col className="diff-col-no" />
                <col />
              </colgroup>
              <tbody>
                {(result.rows ?? []).map((r, i) => (
                  <TextRow key={i} r={r} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {result?.kind === "excel" && !result.same && (
        <div className="diff-view" data-testid="diff-view">
          <p className="muted" data-testid="diff-summary">
            {t("diff.excelSummary", { count: (result.total ?? 0).toLocaleString() })}
          </p>
          {(result.sheets ?? [])
            .filter((s) => s.status !== "same")
            .map((s) => (
              <div key={s.name} className="diff-sheet" data-sheet={s.name}>
                <h3 className="sign-title">
                  {s.status === "added"
                    ? t("diff.sheetAdded", { name: s.name })
                    : s.status === "removed"
                      ? t("diff.sheetRemoved", { name: s.name })
                      : t("diff.sheetChanged", { name: s.name, count: (s.count ?? 0).toLocaleString() })}
                </h3>
                {s.changes.length > 0 && (
                  <div className="diff-scroll">
                    <table className="engine-table diff-cells">
                      <thead>
                        <tr>
                          <th>{t("diff.where")}</th>
                          <th>{t("diff.before")}</th>
                          <th>{t("diff.after")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {s.changes.map((c, i) => (
                          <tr key={i} className={`diff-${c.t}`} data-at={c.at}>
                            <td className="diff-where">
                              {c.t === "cell" ? c.at : t(c.t === "row_added" ? "diff.rowAdded" : "diff.rowRemoved", { row: c.at })}
                              {c.was && <span className="muted"> {t("diff.was", { at: c.was })}</span>}
                            </td>
                            <td className="diff-a">{c.a ?? ""}</td>
                            <td className="diff-b">{c.b ?? ""}</td>
                          </tr>
                        ))}
                        {s.more > 0 && (
                          <tr className="diff-skip">
                            <td colSpan={3}>{t("diff.moreCells", { count: s.more.toLocaleString() })}</td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ))}
        </div>
      )}
    </>
  );
}
