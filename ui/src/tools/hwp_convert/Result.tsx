// 한글 → PDF 결과: 원본 안의 미리보기 그림과 변환된 첫 쪽을 나란히 보여 준다(서식이 맞는지 눈으로 확인).
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import type { Job } from "../../types";

export function HwpCompare({ jobs }: { jobs: Job[] }) {
  const job = jobs.find((j) => j.state === "done" && j.outputs[0]?.toLowerCase().endsWith(".pdf"));
  const [before, setBefore] = useState<string | null>(null);
  const [after, setAfter] = useState<string | null>(null);

  useEffect(() => {
    if (!job) return;
    let alive = true;
    void (async () => {
      const api = await getApi();
      const [a, b] = await Promise.all([api.doc_preview(job.inputs[0]), api.doc_preview(job.outputs[0])]);
      if (alive) {
        setBefore(a);
        setAfter(b);
      }
    })();
    return () => {
      alive = false;
    };
  }, [job]);

  if (!job) return null;
  return (
    <div className="compare" data-testid="hwp-compare">
      <figure>
        <figcaption className="muted">{t("hwp.compare.before")}</figcaption>
        {before ? <img src={before} alt="" /> : <div className="compare-empty muted">{t("hwp.compare.noPreview")}</div>}
      </figure>
      <figure>
        <figcaption className="muted">{t("hwp.compare.after")}</figcaption>
        {after ? <img src={after} alt="" data-testid="compare-after" /> : <div className="compare-empty muted">…</div>}
      </figure>
    </div>
  );
}
