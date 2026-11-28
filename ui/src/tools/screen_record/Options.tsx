// 화면 녹화: 꿀캠처럼 '영역 골라서 녹화'를 누르면 영역을 끌어 고르자마자 녹화를 시작한다(창도 같음).
// 아래에서는 형식(MP4·GIF)·마이크를 고르고, 녹화 중에는 '끝내기' 버튼을 보여 준다.
import { useEffect, useRef, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { OptionsForm } from "../../shell/OptionsForm";
import { runTool, setOption, useStore } from "../../store";
import type { RecordPrepare } from "../../types";
import type { ToolOptionsProps } from "../index";
import { RecordReview } from "./Review";

export function ScreenRecordOptions({
  tool,
  values,
  onChange,
  disabled,
}: ToolOptionsProps) {
  const [prep, setPrep] = useState<RecordPrepare | null>(null);
  const jobs = useStore((s) => s.jobs);
  const recording = Object.values(jobs).some(
    (j) => j.tool_id === "screen_record" && j.state === "running",
  );
  // 녹화가 끝나 확인을 기다리는 작업(확인 창을 띄움)
  const reviewing = Object.values(jobs).find(
    (j) => j.tool_id === "screen_record" && j.state === "running" && j.message?.code === "rec_review",
  );
  // '다시 녹화'를 고르면 그 작업이 끝난 뒤 같은 설정으로 바로 다시 녹화
  const againDone = useRef(new Set<string>());
  useEffect(() => {
    for (const j of Object.values(jobs)) {
      if (j.tool_id === "screen_record" && j.state === "done" && j.note?.code === "rec_again" && !againDone.current.has(j.id)) {
        againDone.current.add(j.id);
        void runTool(tool.id);
      }
    }
  }, [jobs, tool.id]);

  const load = async () => setPrep(await (await getApi()).record_prepare());
  useEffect(() => {
    void load();
  }, []);

  const region = String(values.region ?? "");
  const [, , rw, rh] = region ? region.split(",").map(Number) : [0, 0, 0, 0];

  const [winSize, setWinSize] = useState<{ w: number; h: number } | null>(null);
  const pickWindow = async () => {
    const r = await (await getApi()).record_pick_window();
    if (r) {
      onChange("hwnd", String(r.hwnd));
      setWinSize({ w: r.w, h: r.h });
    }
  };
  const hasWindow = !!values.hwnd && !!winSize;

  const pickRegion = async () => {
    const box = await (await getApi()).record_pick_region();
    if (box) onChange("region", `${box.x},${box.y},${box.w},${box.h}`);
  };

  // 고르자마자 녹화 시작(꿀캠처럼)
  const quickRegion = async () => {
    const box = await (await getApi()).record_pick_region();
    if (!box) return;
    setOption(tool.id, "region", `${box.x},${box.y},${box.w},${box.h}`);
    setOption(tool.id, "target", "region");
    await runTool(tool.id);
  };
  const quickWindow = async () => {
    const r = await (await getApi()).record_pick_window();
    if (!r) return;
    setOption(tool.id, "hwnd", String(r.hwnd));
    setOption(tool.id, "target", "window");
    setWinSize({ w: r.w, h: r.h });
    await runTool(tool.id);
  };

  if (reviewing) return <RecordReview job={reviewing} format={String(values.format ?? "mp4")} />;

  // 고른 뒤 준비 상태: 막대의 [녹화 시작]·Ctrl+Alt+R, 또는 여기서 시작·취소
  const preparing = Object.values(jobs).find(
    (j) =>
      j.tool_id === "screen_record" &&
      j.state === "running" &&
      (j.message?.code === "rec_ready" || j.message?.code === "rec_countdown"),
  );
  if (preparing)
    return (
      <div className="record-live" data-testid="record-ready">
        <span>
          {preparing.message?.code === "rec_countdown"
            ? t("record.countdown", { n: Number(preparing.message.params.n ?? 3) })
            : t("record.ready")}
        </span>
        <button
          className="btn danger"
          onClick={async () => void (await getApi()).record_start()}
          disabled={preparing.message?.code === "rec_countdown"}
          data-testid="record-go"
        >
          {t("record.go")}
        </button>
        <button className="btn ghost" onClick={async () => void (await getApi()).record_stop()} data-testid="record-cancel">
          {t("record.cancel")}
        </button>
      </div>
    );

  if (recording)
    return (
      <div className="record-live" data-testid="record-live">
        <span className="record-dot" />
        <span>{t("record.live")}</span>
        <button
          className="btn danger"
          onClick={async () => void (await getApi()).record_stop()}
          data-testid="record-stop"
        >
          {t("record.stop")}
        </button>
      </div>
    );

  return (
    <div className="record-options">
      <div className="record-quick" data-testid="record-quick">
        <button
          className="btn primary big"
          onClick={() => void quickRegion()}
          disabled={disabled}
          data-testid="record-quick-region"
        >
          {t("record.quickRegion")}
        </button>
        <button
          className="btn big"
          onClick={() => void quickWindow()}
          disabled={disabled}
          data-testid="record-quick-window"
        >
          {t("record.quickWindow")}
        </button>
        <p className="muted small-hint">{t("record.quickHint")}</p>
      </div>
      {prep && (
        <p className="muted" data-testid="record-encoder">
          {prep.encoder.gpu
            ? t("record.gpu", { name: prep.encoder.name })
            : t("record.cpu")}
        </p>
      )}
      <OptionsForm
        options={tool.options}
        values={values}
        onChange={onChange}
        disabled={disabled}
      />

      {values.target === "region" && (
        <div className="row record-pick">
          <button
            className="btn"
            onClick={() => void pickRegion()}
            disabled={disabled}
            data-testid="record-pick-region"
          >
            {region ? t("record.repick") : t("record.pick")}
          </button>
          <span className={region ? "" : "muted"}>
            {region
              ? t("record.size", { w: rw, h: rh })
              : t("record.needRegion")}
          </span>
        </div>
      )}

      {values.target === "window" && (
        <div className="row record-pick">
          <button
            className="btn"
            onClick={() => void pickWindow()}
            disabled={disabled}
            data-testid="record-pick-window"
          >
            {hasWindow ? t("record.repickWindow") : t("record.pickWindow")}
          </button>
          <span
            className={hasWindow ? "" : "muted"}
            data-testid="record-window-size"
          >
            {hasWindow
              ? t("record.windowSize", { w: winSize!.w, h: winSize!.h })
              : t("record.needWindow")}
          </span>
        </div>
      )}

      <div className="option-row">
        <label htmlFor="record-mic" className="option-label">
          {t("record.mic")}
        </label>
        <select
          id="record-mic"
          value={String(values.mic ?? "")}
          onChange={(e) => onChange("mic", e.target.value)}
          disabled={disabled}
          data-testid="record-mic"
        >
          <option value="">{t("record.noMic")}</option>
          {(prep?.mics ?? []).map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </div>
      <p className="muted record-hint">{t("record.hint")}</p>
    </div>
  );
}
