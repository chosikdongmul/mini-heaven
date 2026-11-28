// 자막 편집: 만든 SRT를 바로 열어 문장과 시간을 고치고 저장한다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { formatClock, parseClock } from "../../lib/format";
import { toast } from "../../store";
import type { Job, SubtitleCue } from "../../types";

export function SubtitleEditor({ jobs }: { jobs: Job[] }) {
  const job = jobs.find((j) => j.state === "done" && j.outputs[0]?.toLowerCase().endsWith(".srt"));
  const path = job?.outputs[0];
  const [cues, setCues] = useState<SubtitleCue[] | null>(null);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (!path) return;
    void getApi()
      .then((api) => api.read_srt(path))
      .then(setCues);
  }, [path]);

  if (!path || !cues) return null;
  const update = (i: number, patch: Partial<SubtitleCue>) => {
    setCues(cues.map((c, j) => (j === i ? { ...c, ...patch } : c)));
    setDirty(true);
  };

  return (
    <div className="subtitle-editor" data-testid="subtitle-editor">
      <div className="row">
        <h3 className="sign-title">{t("subtitle.edit", { count: cues.length })}</h3>
        <span className="spacer" />
        <button
          className="btn primary small"
          disabled={!dirty}
          onClick={async () => {
            await (await getApi()).save_srt(path, cues);
            setDirty(false);
            toast(t("subtitle.saved"));
          }}
          data-testid="subtitle-save"
        >
          {t("subtitle.save")}
        </button>
      </div>
      <div className="cue-list">
        {cues.map((c, i) => (
          <div key={i} className="cue-row">
            <span className="cue-no muted">{i + 1}</span>
            <input
              type="text"
              className="clock-input"
              defaultValue={formatClock(c.start)}
              aria-label={t("trim.startLabel")}
              onBlur={(e) => {
                const v = parseClock(e.target.value);
                if (v !== null) update(i, { start: v });
              }}
            />
            <input
              type="text"
              className="clock-input"
              defaultValue={formatClock(c.end)}
              aria-label={t("trim.endLabel")}
              onBlur={(e) => {
                const v = parseClock(e.target.value);
                if (v !== null) update(i, { end: v });
              }}
            />
            <input
              type="text"
              className="cue-text"
              value={c.text}
              onChange={(e) => update(i, { text: e.target.value })}
              aria-label={t("subtitle.text", { n: i + 1 })}
              data-testid={`cue-${i}`}
            />
          </div>
        ))}
      </div>
    </div>
  );
}
