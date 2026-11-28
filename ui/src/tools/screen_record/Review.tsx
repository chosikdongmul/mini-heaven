// 녹화가 끝나면 바로 저장하지 않고 이 창에서 확인한다: 미리 보기, 길이·크기, 앞뒤 자르기, [저장] [다시 녹화] [버리기].
import { useEffect, useRef, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import { formatClock, formatSize } from "../../lib/format";
import type { Job } from "../../types";

interface ReviewInfo {
  path: string;
  duration: number;
  width: number;
  height: number;
  size: number;
}

export function RecordReview({ job, format }: { job: Job; format: string }) {
  const info = job.message!.params as unknown as ReviewInfo;
  const [url, setUrl] = useState<string | null>(null);
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(info.duration);
  const [busy, setBusy] = useState(false);
  const video = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    void getApi()
      .then((api) => api.media_url(info.path))
      .then(setUrl);
  }, [info.path]);

  // 자른 구간 끝에 오면 멈춘다(자른 결과를 미리 보듯)
  useEffect(() => {
    const v = video.current;
    if (!v) return;
    const onTime = () => {
      if (v.currentTime >= end) {
        v.pause();
        v.currentTime = end;
      }
    };
    v.addEventListener("timeupdate", onTime);
    return () => v.removeEventListener("timeupdate", onTime);
  }, [end, url]);

  const seek = (sec: number) => {
    if (video.current) video.current.currentTime = sec;
  };
  const decide = async (action: "save" | "again" | "discard") => {
    setBusy(true);
    // 영상을 멈추고 파일을 놓아준다(긴 녹화를 재생하는 중이면 파일이 열려 있다)
    const v = video.current;
    if (v) {
      v.pause();
      v.removeAttribute("src");
      v.load();
    }
    await (await getApi()).record_review(job.id, action, start, end);
  };
  const trimmed = start > 0.05 || end < info.duration - 0.05;
  const step = 0.1;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="rec-review-title" data-testid="record-review">
      <div className="modal rec-review">
        <h3 id="rec-review-title">{t("record.review.title")}</h3>
        {url ? (
          <video ref={video} className="rec-review-video" src={url} controls autoPlay muted data-testid="record-review-video" />
        ) : (
          <div className="rec-review-video" />
        )}
        <p className="muted small-hint">
          {t("record.review.info", {
            time: formatClock(info.duration),
            w: info.width,
            h: info.height,
            size: formatSize(info.size),
            format: format.toUpperCase(),
          })}
        </p>

        <div className="rec-review-trim">
          <span className="option-label">{t("record.review.trim")}</span>
          <div className="rec-review-range">
            <span className="muted">{t("record.review.start")}</span>
            <input
              type="range"
              min={0}
              max={info.duration}
              step={step}
              value={start}
              onChange={(e) => {
                const v = Math.min(Number(e.target.value), end - 0.2);
                setStart(Math.max(0, v));
                seek(Math.max(0, v));
              }}
              disabled={busy}
              data-testid="record-review-start"
            />
            <span className="rec-review-time">{formatClock(start)}</span>
            <button className="btn small ghost" onClick={() => video.current && setStart(Math.min(video.current.currentTime, end - 0.2))} disabled={busy}>
              {t("record.review.here")}
            </button>
          </div>
          <div className="rec-review-range">
            <span className="muted">{t("record.review.end")}</span>
            <input
              type="range"
              min={0}
              max={info.duration}
              step={step}
              value={end}
              onChange={(e) => {
                const v = Math.max(Number(e.target.value), start + 0.2);
                setEnd(Math.min(info.duration, v));
                seek(Math.max(start, Math.min(info.duration, v) - 1));
              }}
              disabled={busy}
              data-testid="record-review-end"
            />
            <span className="rec-review-time">{formatClock(end)}</span>
            <button className="btn small ghost" onClick={() => video.current && setEnd(Math.max(video.current.currentTime, start + 0.2))} disabled={busy}>
              {t("record.review.here")}
            </button>
          </div>
          {trimmed && <p className="muted small-hint">{t("record.review.trimmed", { time: formatClock(end - start) })}</p>}
        </div>

        <div className="row rec-review-actions">
          <button className="btn primary" onClick={() => void decide("save")} disabled={busy} data-testid="record-review-save">
            {t("record.review.save")}
          </button>
          <button className="btn" onClick={() => void decide("again")} disabled={busy} data-testid="record-review-again">
            {t("record.review.again")}
          </button>
          <span className="spacer" />
          <button className="btn ghost" onClick={() => void decide("discard")} disabled={busy} data-testid="record-review-discard">
            {t("record.review.discard")}
          </button>
        </div>
      </div>
    </div>
  );
}
