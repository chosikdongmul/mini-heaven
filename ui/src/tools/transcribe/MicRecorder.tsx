// 받아쓰기: 파일 대신 노트북 마이크로 바로 녹음하고, [끝내고 받아쓰기]를 누르면 이어서 받아쓴다(회의용).
// 파일 넣는 칸 아래에 [녹음하고 받아쓰기]와 마이크 고르기, 녹음 중에는 그 칸 대신 시간·소리 크기·일시정지·끝내기.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { Icon } from "../../shell/Icon";
import { runTool } from "../../store";
import type { Job } from "../../types";
import type { InputExtraProps } from "../index";

type Mic = { id: string; name: string };

const LIVE = ["mic_starting", "mic_recording", "mic_paused"];

export function isRecordingJob(job: Job): boolean {
  // 시작 직전(아직 소식 없음)부터 끝내기를 누를 때까지
  if (job.state === "queued") return true;
  return (
    job.state === "running" && (!job.message || LIVE.includes(job.message.code))
  );
}

function fileName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

export function MicRecorder({
  tool,
  job,
  values,
  onChange,
  disabled,
}: InputExtraProps) {
  const [mics, setMics] = useState<Mic[] | null>(null);

  useEffect(() => {
    if (mics) return;
    let alive = true;
    void getApi()
      .then((api) => api.mic_devices())
      .then((list) => alive && setMics(list));
    return () => {
      alive = false;
    };
  }, [mics]);

  // 고른 마이크가 없거나 빠졌으면 첫 번째 마이크
  const chosen = String(values.mic ?? "");
  useEffect(() => {
    if (mics && !mics.some((m) => m.id === chosen))
      onChange("mic", mics[0]?.id ?? "");
  }, [mics, chosen]);

  if (job && isRecordingJob(job)) {
    const paused = job.message?.code === "mic_paused";
    const time = String(job.message?.params.time ?? "00:00");
    const level = Math.max(
      0,
      Math.min(1, Number(job.message?.params.level ?? 0)),
    );
    return (
      <div
        className={`mic-live ${paused ? "paused" : ""}`}
        data-testid="mic-live"
      >
        <div className="mic-live-head">
          <span className={paused ? "mic-dot-paused" : "record-dot"} />
          <strong>{paused ? t("mic.paused") : t("mic.recording")}</strong>
          <span className="mic-time" data-testid="mic-time">
            {time}
          </span>
        </div>
        <div className="mic-meter" aria-hidden="true">
          <div
            className="mic-meter-fill"
            style={{ transform: `scaleX(${level})` }}
          />
        </div>
        <div className="row mic-live-buttons">
          <button
            className="btn primary"
            onClick={async () => void (await getApi()).mic_stop()}
            data-testid="mic-stop"
          >
            {t("mic.stop")}
          </button>
          <button
            className="btn"
            onClick={async () => void (await getApi()).mic_pause()}
            data-testid="mic-pause"
          >
            <Icon name={paused ? "play" : "pause"} size={16} />
            {paused ? t("mic.resume") : t("mic.pause")}
          </button>
        </div>
        <p className="muted small-hint">{t("mic.liveHint")}</p>
      </div>
    );
  }

  if (job?.inputs[0])
    return (
      <div className="mic-file" data-testid="mic-file">
        <Icon name="speech" size={18} />
        <span>{t("mic.recorded")}</span>
        <strong title={job.inputs[0]}>{fileName(job.inputs[0])}</strong>
      </div>
    );

  const none = mics !== null && mics.length === 0;
  return (
    <div className="mic-start" data-testid="mic-start">
      <div className="mic-or">
        <span>{t("mic.or")}</span>
      </div>
      <div className="row mic-start-row">
        <button
          className="btn"
          onClick={() => void runTool(tool.id, { record: true })}
          disabled={disabled || !mics?.length || !chosen}
          data-testid="mic-start-button"
        >
          <span className="record-dot still" />
          {t("mic.start")}
        </button>
        {mics && mics.length > 1 && (
          <select
            value={chosen}
            onChange={(e) => onChange("mic", e.target.value)}
            disabled={disabled}
            aria-label={t("mic.device")}
            data-testid="mic-device"
          >
            {mics.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        )}
        {mics && mics.length === 1 && (
          <span className="muted">{mics[0].name}</span>
        )}
      </div>
      <p className="muted small-hint">{none ? t("mic.none") : t("mic.hint")}</p>
    </div>
  );
}
