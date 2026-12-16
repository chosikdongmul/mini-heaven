// 모든 도구가 쓰는 공통 화면: 파일 넣기 → 옵션 → 실행 → 결과
import { useEffect, useMemo, useRef, useState } from "react";
import { getApi } from "../bridge";
import { Character } from "../characters/Character";
import { t, tDynamic } from "../i18n";
import { updateEnginesWithToast } from "../lib/engineUpdate";
import {
  addInputs, defaultOptions, passTo, removeInput, resetTool, runTool, setOption, toggleFavorite, useStore, pasteFromClipboard,
} from "../store";
import { toolInputExtras, toolOptionScreens, toolPrepareScreens, toolResultScreens } from "../tools";
import { EngineGate } from "./EngineGate";
import type { FileInfo, Job, Manifest } from "../types";
import { Icon } from "./Icon";
import { useClipboardStatus } from "./usePaste";
import { JobRow, isActive } from "./JobRow";
import { FileList } from "./FileList";
import { OptionsForm } from "./OptionsForm";

const EMPTY_INPUTS: FileInfo[] = [];
const EMPTY_OPTIONS: Record<string, unknown> = {};

export function ToolView({ tool }: { tool: Manifest }) {
  const inputs = useStore((s) => s.toolInputs[tool.id] ?? EMPTY_INPUTS);
  const chosen = useStore((s) => s.toolOptions[tool.id] ?? EMPTY_OPTIONS);
  const batch = useStore((s) => s.toolBatch[tool.id]);
  const lastRun = useStore((s) => s.toolRanWith[tool.id]);
  const jobsMap = useStore((s) => s.jobs);
  const favorites = useStore((s) => s.settings?.favorites);
  const category = useStore((s) => s.boot?.categories.find((c) => c.id === tool.category));

  const values = useMemo(() => ({ ...defaultOptions(tool), ...chosen }), [tool, chosen]);
  const jobs = useMemo(
    () => (batch ? Object.values(jobsMap).filter((j) => j.batch === batch).sort((a, b) => a.created - b.created) : []),
    [jobsMap, batch],
  );
  const running = jobs.some(isActive);
  const finished = jobs.length > 0 && !running;
  const fav = favorites?.includes(tool.id) ?? false;
  const CustomOptions = toolOptionScreens[tool.id];
  // 파일을 넣기 전에 먼저 할 일(예: 서명·도장 만들기)이 있으면 그것이 1단계
  const Prepare = toolPrepareScreens[tool.id];
  const base = Prepare ? 1 : 0;
  const runSection = useRef<HTMLElement>(null);
  const hasInputs = tool.inputs.length > 0;
  const needInputs = hasInputs && !tool.inputs_optional;
  const needLink = !!tool.link && !String(values.url ?? "").trim();
  const step = { input: 1 + base, options: (hasInputs ? 2 : 1) + base, run: (hasInputs ? 3 : 2) + base };
  const [enginesReady, setEnginesReady] = useState(true);
  // 파일 넣는 칸에 덧붙이는 것(받아쓰기의 마이크 녹음). 파일 없이 시작한 작업이 도는 동안은 칸 대신 그것을 보여 준다
  const InputExtra = toolInputExtras[tool.id];
  const extraJob = InputExtra ? jobs.find((j) => j.options.record === true && isActive(j)) : undefined;
  // 끝난 뒤 설정을 바꾸면 [새로 하기] 없이 같은 파일로 다시 실행(숨은 옵션·도구 전용 화면이 정하는 값은 보지 않는다)
  const ranWith = finished ? lastRun : undefined;
  const same = (a: unknown, b: unknown) =>
    typeof a === "object" || typeof b === "object" ? JSON.stringify(a) === JSON.stringify(b) : String(a) === String(b);
  const optionsChanged =
    !!ranWith &&
    !(needInputs && inputs.length === 0) &&
    tool.options.some((o) => !o.hidden && o.id in ranWith && !same(ranWith[o.id], values[o.id]));
  const extraProps = {
    tool, values, onChange: (k: string, v: unknown) => setOption(tool.id, k, v), disabled: running || !enginesReady,
  };

  const pick = async () => {
    const api = await getApi();
    await addInputs(tool.id, await api.pick_files(tool.id));
  };
  // 클립보드에 넣을 것이 있으면 [클립보드에서 가져오기](Ctrl+V 와 같음): 복사한 파일은 어느 도구든, 그림은 그림을 받는 도구만
  const clip = useClipboardStatus();
  const takesImages = tool.inputs.some((p) => p === "*/*" || p.startsWith("image/") || p === ".png");
  const canPaste = clip.files || (clip.image && takesImages);
  const pasteButton = (className: string) =>
    canPaste ? (
      <button
        className={className}
        onClick={() => void pasteFromClipboard()}
        disabled={running}
        title={t("clipboard.pasteKey")}
        data-testid="paste-clipboard"
      >
        {t("clipboard.paste")}
      </button>
    ) : null;

  return (
    <div className="page tool-view" data-testid={`tool-${tool.id}`}>
      <header className="tool-head">
        <div>
          <div className="eyebrow">{category?.name}</div>
          <h1>{tool.name}</h1>
          {tool.description && <p className="muted">{tool.description}</p>}
        </div>
        <button
          className={`star big ${fav ? "on" : ""}`}
          onClick={() => void toggleFavorite(tool.id)}
          aria-pressed={fav}
          aria-label={fav ? t("tool.unfavorite") : t("tool.favorite")}
          title={fav ? t("tool.unfavorite") : t("tool.favorite")}
        >
          <Icon name="star" filled={fav} size={22} />
        </button>
      </header>

      <EngineGate toolId={tool.id} options={values} onReady={setEnginesReady} />

      {Prepare && (
        <section className="panel" data-testid="prepare-step">
          <h2 className="step"><span className="step-no">1</span>{tool.prepare_label}</h2>
          <Prepare tool={tool} inputs={inputs} values={values} onChange={(k, v) => setOption(tool.id, k, v)} disabled={running} />
        </section>
      )}

      {/* 파일 넣기 */}
      {tool.inputs.length > 0 && (
        <section className="panel">
          <h2 className="step"><span className="step-no">{step.input}</span>{t("tool.step.input")}</h2>
          {inputs.length === 0 && InputExtra && extraJob ? (
            <InputExtra {...extraProps} job={extraJob} />
          ) : inputs.length === 0 ? (
            <div className="dropzone" data-testid="dropzone">
              <Character name="idle" size={96} />
              <p className="dropzone-title">{t("tool.dropHere")}</p>
              {tool.multi && <p className="muted">{t("tool.dropHereSub")}</p>}
              <div className="row dropzone-buttons">
                <button className="btn" onClick={() => void pick()} disabled={running}>
                  {t("tool.pick")}
                </button>
                {pasteButton("btn")}
              </div>
              {InputExtra && <InputExtra {...extraProps} />}
            </div>
          ) : (
            <>
              <FileList toolId={tool.id} files={inputs} ordered={tool.batch === "all"} disabled={running} />
              <div className="row">
                {(tool.multi || finished) && (
                  <button className="btn ghost" onClick={() => void pick()} disabled={running} data-testid="add-more">
                    <Icon name="plus" size={16} />
                    {finished ? t("tool.pickNew") : t("tool.addMore")}
                  </button>
                )}
                {tool.multi && pasteButton("btn ghost")}
                <button className="btn ghost" onClick={() => removeInput(tool.id)} disabled={running}>
                  {t("tool.clearInputs")}
                </button>
              </div>
            </>
          )}
        </section>
      )}

      {/* 2. 옵션 */}
      <section className="panel">
        <h2 className="step"><span className="step-no">{step.options}</span>{tool.options_label ?? (tool.link ? t("tool.step.link") : t("tool.step.options"))}</h2>
        {CustomOptions ? (
          <CustomOptions tool={tool} inputs={inputs} values={values} onChange={(k, v) => setOption(tool.id, k, v)} disabled={running} />
        ) : (
          <OptionsForm options={tool.options} values={values} onChange={(k, v) => setOption(tool.id, k, v)} disabled={running} />
        )}
      </section>

      {/* 3. 실행 (바로 보여 주는 도구는 없음) */}
      {!tool.instant && (
      <section className="panel" ref={runSection}>
        <h2 className="step"><span className="step-no">{step.run}</span>{t("tool.step.run")}</h2>
        {!running && !finished && (
          <div className="run-row">
            <button
              className="btn primary big"
              disabled={(needInputs && inputs.length === 0) || needLink || !enginesReady}
              onClick={() =>
                void runTool(tool.id).then(() => runSection.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }))
              }
              data-testid="run"
            >
              {inputs.length > 1 && tool.batch === "each" ? t("tool.runMany", { count: inputs.length }) : (tool.run_label ?? t("tool.run"))}
            </button>
            {needInputs && inputs.length === 0 && <span className="muted">{t("tool.needInput")}</span>}
            {needLink && <span className="muted">{t("tool.needLink")}</span>}
          </div>
        )}
        {running && (
          <div className="progress-area" data-testid="progress-area">
            <Character name="working" size={72} className="wobble" />
            <div className="job-list">{jobs.map((j) => <JobRow key={j.id} job={j} />)}</div>
          </div>
        )}
        {optionsChanged && (
          <div className="run-row rerun-row">
            <button
              className="btn primary"
              onClick={() => void runTool(tool.id)}
              disabled={needLink || !enginesReady}
              data-testid="rerun"
            >
              <Icon name="refresh" size={18} />
              {t("tool.rerun")}
            </button>
            <span className="muted">{t("tool.rerunHint")}</span>
          </div>
        )}
        {finished && <Result tool={tool} jobs={jobs} />}
      </section>
      )}
    </div>
  );
}

function Result({ tool, jobs }: { tool: Manifest; jobs: Job[] }) {
  const done = jobs.filter((j) => j.state === "done");
  const failed = jobs.filter((j) => j.state === "failed");
  const outputs = done.flatMap((j) => j.outputs);
  const allCanceled = jobs.every((j) => j.state === "canceled");
  const [targets, setTargets] = useState<string[] | null>(null);
  const [showPass, setShowPass] = useState(false);
  const [updating, setUpdating] = useState(false);
  const tools = useStore((s) => s.boot?.tools);

  // 다운로드 실패: 엔진(yt-dlp)을 최신으로 바꾸고 같은 설정으로 다시
  const updateAndRetry = async () => {
    setUpdating(true);
    try {
      await updateEnginesWithToast();
      await runTool(tool.id);
    } finally {
      setUpdating(false);
    }
  };

  useEffect(() => {
    let alive = true;
    if (outputs.length)
      void getApi().then((api) => api.recommend(outputs)).then((ids) => alive && setTargets(ids.filter((id) => id !== tool.id)));
    return () => {
      alive = false;
    };
  }, [outputs.join("|")]);

  let character: "done" | "fail" | null = done.length ? "done" : failed.length ? "fail" : null;
  let title = t("tool.done");
  if (allCanceled) title = t("tool.canceled");
  else if (!done.length) title = t("tool.failed");
  else if (failed.length) title = t("tool.doneSome", { done: done.length, failed: failed.length });
  if (allCanceled) character = null;

  const firstError = failed[0]?.error;
  const ResultExtra = toolResultScreens[tool.id];

  return (
    <div className={`result ${done.length ? "ok" : "bad"}`} data-testid="result" data-outcome={allCanceled ? "canceled" : done.length ? "done" : "failed"}>
      <div className="result-head">
        {character && <Character name={character} size={88} pet="right" />}
        <div className="result-text">
          <h3>{title}</h3>
          {done.length > 0 && tool.result_note && <p className="note" data-testid="result-note">{tool.result_note}</p>}
          {done.find((j) => j.note) && (
            <p className="note" data-testid="job-note">
              {tDynamic(`note.${done.find((j) => j.note)!.note!.code}`, done.find((j) => j.note)!.note!.params)}
            </p>
          )}
          {firstError && (
            <div className="error-box" data-testid="error">
              <strong>{tDynamic(`error.${firstError.code}.title`, firstError.params, "error.unexpected.title")}</strong>
              <p>{tDynamic(`error.${firstError.code}.hint`, firstError.params, "error.unexpected.hint")}</p>
              {firstError.detail && <code>{firstError.detail}</code>}
            </div>
          )}
          <div className="row">
            {firstError?.params?.update_retry === true && (
              <button className="btn primary" onClick={() => void updateAndRetry()} disabled={updating} data-testid="update-retry">
                <Icon name="refresh" size={18} />
                {updating ? t("settings.engines.updating") : t("tool.updateRetry")}
              </button>
            )}
            {outputs.length > 0 && (
              <>
                <button className="btn primary" onClick={async () => void (await getApi()).open_folder(outputs[0])} data-testid="open-folder">
                  <Icon name="folder" size={18} />
                  {t("tool.openFolder")}
                </button>
                {outputs.length === 1 && (
                  <button className="btn" onClick={async () => void (await getApi()).open_file(outputs[0])}>
                    <Icon name="file" size={18} />
                    {t("tool.openFile")}
                  </button>
                )}
                <button className="btn" onClick={() => setShowPass(!showPass)} aria-expanded={showPass}>
                  <Icon name="arrowRight" size={18} />
                  {t("tool.passTo")}
                </button>
              </>
            )}
            <button className="btn ghost" onClick={() => resetTool(tool.id)} data-testid="again">
              <Icon name="refresh" size={18} />
              {t("tool.again")}
            </button>
          </div>
          {showPass && (
            <div className="pass-list">
              {targets && targets.length ? (
                targets.map((id) => {
                  const target = tools?.find((x) => x.id === id);
                  return target ? (
                    <button key={id} className="chip button" onClick={() => void passTo(id, outputs)}>
                      {target.name}
                    </button>
                  ) : null;
                })
              ) : (
                <span className="muted">{t("tool.passToNone")}</span>
              )}
            </div>
          )}
        </div>
      </div>
      {ResultExtra && <ResultExtra jobs={jobs} />}
      {jobs.length > 1 && <div className="job-list">{jobs.map((j) => <JobRow key={j.id} job={j} />)}</div>}
    </div>
  );
}
