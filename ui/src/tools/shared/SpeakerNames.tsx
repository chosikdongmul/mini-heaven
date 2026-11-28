// 받아쓰기·자막 결과에서 '사람1·사람2'를 실제 이름으로 바꾼다(말한 사람 나누기를 켰을 때만 보임).
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { toast } from "../../store";
import type { Job } from "../../types";
import { SubtitleEditor } from "../subtitle_generate/Result";

export function SpeakerNames({ jobs, onRenamed }: { jobs: Job[]; onRenamed?: () => void }) {
  const job = jobs.find((j) => j.state === "done" && j.outputs.length > 0);
  const path = job?.outputs[0];
  const [names, setNames] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const load = async () => {
    if (!path) return;
    setNames(await (await getApi()).speaker_names(path));
    setEdits({});
  };
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path]);

  if (!path || names.length === 0) return null;
  const changed = Object.entries(edits).some(([old, v]) => v.trim() && v.trim() !== old);

  return (
    <div className="speaker-names" data-testid="speaker-names">
      <h3 className="sign-title">{t("speakers.title", { n: names.length })}</h3>
      <p className="muted small-hint">{t("speakers.hint")}</p>
      <div className="speaker-grid">
        {names.map((name) => (
          <label key={name} className="speaker-row">
            <span className="speaker-old">{name}</span>
            <input
              type="text"
              value={edits[name] ?? ""}
              placeholder={t("speakers.placeholder")}
              maxLength={30}
              onChange={(e) => setEdits({ ...edits, [name]: e.target.value })}
              data-testid="speaker-input"
            />
          </label>
        ))}
      </div>
      <div className="row">
        <button
          className="btn primary small"
          disabled={!changed || busy}
          onClick={async () => {
            setBusy(true);
            try {
              await (await getApi()).rename_speakers(path, edits);
              toast(t("speakers.renamed"));
              await load();
              onRenamed?.();
            } finally {
              setBusy(false);
            }
          }}
          data-testid="speaker-rename"
        >
          {t("speakers.rename")}
        </button>
      </div>
    </div>
  );
}

/** 자막: 이름 바꾸기 + 자막 편집(이름을 바꾸면 편집 화면을 다시 불러옴) */
export function SubtitleResult({ jobs }: { jobs: Job[] }) {
  const [version, setVersion] = useState(0);
  return (
    <>
      <SpeakerNames jobs={jobs} onRenamed={() => setVersion((v) => v + 1)} />
      <SubtitleEditor key={version} jobs={jobs} />
    </>
  );
}
