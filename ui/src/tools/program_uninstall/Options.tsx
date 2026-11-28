// 프로그램 강제 제거: 목록 → 고르기 → (1) 정상 제거 또는 (2) 남은 것 찾기 → 골라서 지우기(확인 창) → 결과.
// 지우는 쪽은 백엔드가 다시 찾아본 항목만 지운다. 폴더는 휴지통, 레지스트리는 .reg 백업 후.
import { useEffect, useMemo, useState } from "react";
import { getApi } from "../../bridge";
import { t, tDynamic } from "../../i18n";
import { formatSize, normalize } from "../../lib/format";
import type { UninstallItem, UninstallProgram, UninstallResult } from "../../types";
import type { ToolOptionsProps } from "../index";

type Phase = "idle" | "scanning" | "picking" | "confirm" | "working" | "done";

function Problems({ p }: { p: UninstallProgram }) {
  if (!p.problems.length && !p.protected) return <p className="muted">{t("uninstall.healthy")}</p>;
  return (
    <ul className="uninstall-problems">
      {p.problems.map((c) => (
        <li key={c}>{tDynamic(`uninstall.problem.${c}`)}</li>
      ))}
      {p.protected && <li className="uninstall-protected">{tDynamic(`uninstall.protected.${p.protected}`)}</li>}
    </ul>
  );
}

export function ProgramUninstallOptions({ disabled }: ToolOptionsProps) {
  const [programs, setPrograms] = useState<UninstallProgram[] | null>(null);
  const [query, setQuery] = useState("");
  const [brokenOnly, setBrokenOnly] = useState(false);
  // 고른 프로그램은 따로 들고 있는다(지운 뒤 목록에서 사라져도 결과가 보이게)
  const [selected, setSelected] = useState<UninstallProgram | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [items, setItems] = useState<UninstallItem[]>([]);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [message, setMessage] = useState<string | null>(null);
  const [result, setResult] = useState<UninstallResult | null>(null);

  const load = async () => {
    setPrograms(await (await getApi()).uninstall_list());
  };
  useEffect(() => {
    void load();
  }, []);

  const shown = useMemo(() => {
    const q = normalize(query);
    return (programs ?? []).filter(
      (p) => (!brokenOnly || p.problems.length > 0) && (!q || normalize(`${p.name} ${p.publisher}`).includes(q)),
    );
  }, [programs, query, brokenOnly]);

  const pick = (p: UninstallProgram) => {
    setSelected(p);
    setPhase("idle");
    setItems([]);
    setMessage(null);
    setResult(null);
  };

  const runNormal = async () => {
    if (!selected) return;
    const status = await (await getApi()).uninstall_run(selected.id);
    setMessage(tDynamic(`uninstall.run.${status}`, {}, "uninstall.run.launch_failed"));
  };

  const scan = async () => {
    if (!selected) return;
    setPhase("scanning");
    setMessage(null);
    const r = await (await getApi()).uninstall_scan(selected.id);
    if (r.error) {
      setMessage(tDynamic(`uninstall.error.${r.error}`, {}, "uninstall.error.failed"));
      setPhase("idle");
      return;
    }
    setItems(r.items ?? []);
    setChecked(new Set((r.items ?? []).filter((i) => i.default).map((i) => i.id)));
    setPhase("picking");
  };

  const execute = async () => {
    if (!selected) return;
    setPhase("working");
    const r = await (await getApi()).uninstall_execute(selected.id, [...checked]);
    setResult(r);
    setPhase("done");
    await load();
  };

  const toggle = (id: string) => {
    const next = new Set(checked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setChecked(next);
  };

  const chosen = items.filter((i) => checked.has(i.id));
  const needsAdmin = chosen.some((i) => i.admin);
  const busy = disabled || phase === "scanning" || phase === "working";

  return (
    <div className="uninstall">
      <div className="row uninstall-bar">
        <input
          type="search"
          className="uninstall-search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("uninstall.search")}
          aria-label={t("uninstall.search")}
          data-testid="uninstall-search"
        />
        <label className="uninstall-check">
          <input type="checkbox" checked={brokenOnly} onChange={(e) => setBrokenOnly(e.target.checked)} data-testid="uninstall-broken-only" />
          {t("uninstall.brokenOnly")}
        </label>
        <span className="spacer" />
        <span className="muted">{programs ? t("uninstall.count", { count: shown.length }) : t("uninstall.loading")}</span>
        <button className="btn small" onClick={() => void load()} disabled={busy}>
          {t("uninstall.reload")}
        </button>
      </div>

      <div className="uninstall-list" role="listbox" aria-label={t("uninstall.listLabel")} data-testid="uninstall-list">
        {shown.map((p) => (
          <button
            key={p.id}
            role="option"
            aria-selected={p.id === selected?.id}
            className={`uninstall-row ${p.id === selected?.id ? "on" : ""}`}
            onClick={() => pick(p)}
            disabled={busy}
            data-id={p.id}
          >
            <span className="uninstall-name">
              {p.name}
              {p.problems.length > 0 && <span className="pill warn">{t("uninstall.broken")}</span>}
              {p.protected && <span className="pill quiet">{t("uninstall.protectedBadge")}</span>}
            </span>
            <span className="muted uninstall-meta">
              {[p.publisher, p.version, p.size_kb ? formatSize(p.size_kb * 1024) : "", p.date].filter(Boolean).join(" · ")}
            </span>
          </button>
        ))}
        {programs && shown.length === 0 && <p className="muted uninstall-empty">{t("uninstall.none")}</p>}
      </div>

      {selected && (
        <div className="uninstall-detail" data-testid="uninstall-detail">
          <h3 className="sign-title">{selected.name}</h3>
          <p className="muted uninstall-where">{selected.location || t("uninstall.noLocation")}</p>
          <Problems p={selected} />

          {phase !== "done" && (
            <div className="row">
              <button className="btn primary" onClick={() => void runNormal()} disabled={busy} data-testid="uninstall-normal">
                {t("uninstall.normal")}
              </button>
              {!selected.protected && (
                <button className="btn" onClick={() => void scan()} disabled={busy} data-testid="uninstall-scan">
                  {phase === "scanning" ? t("uninstall.scanning") : t("uninstall.scan")}
                </button>
              )}
            </div>
          )}
          {message && (
            <p className="note" data-testid="uninstall-message">
              {message}
            </p>
          )}

          {(phase === "picking" || phase === "confirm") && (
            <div className="uninstall-items" data-testid="uninstall-items">
              <p className="muted">{t("uninstall.pickHint")}</p>
              {items.map((i) => (
                <label key={i.id} className="uninstall-item" data-kind={i.kind}>
                  <input type="checkbox" checked={checked.has(i.id)} onChange={() => toggle(i.id)} disabled={busy} />
                  <span className="uninstall-item-text">
                    <span className="uninstall-item-head">
                      <strong>{tDynamic(`uninstall.kind.${i.kind}`)}</strong>
                      {i.size > 0 && <span className="muted">{formatSize(i.size)}</span>}
                      {i.admin && <span className="pill quiet">{t("uninstall.admin")}</span>}
                    </span>
                    <span className="uninstall-path">{i.display}</span>
                    {!i.default && <span className="muted uninstall-item-note">{tDynamic(`uninstall.kindNote.${i.kind}`)}</span>}
                  </span>
                </label>
              ))}
              <div className="row">
                <button
                  className="btn danger"
                  onClick={() => setPhase("confirm")}
                  disabled={busy || chosen.length === 0}
                  data-testid="uninstall-delete"
                >
                  {t("uninstall.delete", { count: chosen.length })}
                </button>
              </div>
            </div>
          )}

          {phase === "working" && <p className="muted">{needsAdmin ? t("uninstall.workingAdmin") : t("uninstall.working")}</p>}

          {phase === "done" && result && (
            <div className="uninstall-result" data-testid="uninstall-result">
              {result.error ? (
                <p className="error-text">{tDynamic(`uninstall.error.${result.error}`, {}, "uninstall.error.failed")}</p>
              ) : (
                <>
                  <ul className="uninstall-outcomes">
                    {(result.results ?? []).map((r) => (
                      <li key={r.id} className={r.outcome === "ok" ? "ok" : "bad"} data-outcome={r.outcome}>
                        {r.outcome === "ok" ? "✓ " : "✗ "}
                        {tDynamic(`uninstall.kind.${r.kind}`)} — {tDynamic(`uninstall.outcome.${r.outcome}`, {}, "uninstall.outcome.failed")}
                        <span className="uninstall-path">{r.display}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="note">{t("uninstall.undoHint")}</p>
                  {result.backup && (
                    <button className="btn" onClick={async () => void (await getApi()).open_folder(result.backup!)} data-testid="uninstall-backup">
                      {t("uninstall.openBackup")}
                    </button>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      )}

      {phase === "confirm" && selected && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="uninstall-confirm-title" data-testid="uninstall-confirm">
          <div className="modal">
            <h3 id="uninstall-confirm-title">{t("uninstall.confirm.title", { name: selected.name })}</h3>
            <ul className="uninstall-confirm-list">
              {chosen.map((i) => (
                <li key={i.id}>
                  {tDynamic(`uninstall.kind.${i.kind}`)}: <span className="uninstall-path">{i.display}</span>
                </li>
              ))}
            </ul>
            <p>{t("uninstall.confirm.body")}</p>
            {needsAdmin && <p className="muted">{t("uninstall.confirm.admin")}</p>}
            <div className="row">
              <button className="btn danger" onClick={() => void execute()} data-testid="uninstall-confirm-yes">
                {t("uninstall.confirm.yes")}
              </button>
              <button className="btn" autoFocus onClick={() => setPhase("picking")} data-testid="uninstall-confirm-no">
                {t("uninstall.confirm.no")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
