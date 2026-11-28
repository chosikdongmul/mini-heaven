// 지난 캡처: 작은 그림을 쪽으로 나눠 보여 주고, 누르면 원본과 저장해 둔 표시(되돌리기·다시 하기 포함)를 다시 연다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t } from "../../i18n";
import type { CaptureHistory as History } from "../../types";

const PER_PAGE = 12;

/** 쪽 번호: 처음·끝·지금 쪽 주변만, 사이는 … */
function pageList(page: number, pages: number): (number | null)[] {
  const out: (number | null)[] = [];
  for (let p = 1; p <= pages; p++) {
    if (p === 1 || p === pages || Math.abs(p - page) <= 1) out.push(p);
    else if (out[out.length - 1] !== null) out.push(null);
  }
  return out;
}

const when = (sec: number) =>
  new Date(sec * 1000).toLocaleString(undefined, {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

export function CaptureHistory({
  current,
  refresh,
  onOpen,
  onDeleted,
  disabled,
}: {
  current: string;
  refresh: number;
  onOpen: (id: string) => void;
  onDeleted: (ids: string[]) => void;
  disabled: boolean;
}) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<History | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);

  const load = async (p = page) => {
    const h = await (await getApi()).capture_history(p, PER_PAGE);
    setData(h);
    if (h.page !== p) setPage(h.page);
  };
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, refresh]);

  if (!data || data.total === 0) return null;

  return (
    <section className="capture-history" data-testid="capture-history">
      <div className="row capture-history-head">
        <h3>{t("capture.history.title")}</h3>
        <span className="muted small-hint">
          {t("capture.history.keep", {
            total: data.total,
            max: data.keep.max,
            days: data.keep.days,
          })}
        </span>
        <span className="spacer" />
        {confirmClear ? (
          <>
            <span className="muted">{t("capture.history.clearAsk")}</span>
            <button
              className="btn small danger"
              onClick={async () => {
                await (await getApi()).capture_clear();
                setConfirmClear(false);
                onDeleted(current ? [current] : []);
                setPage(1);
                void load(1);
              }}
              data-testid="capture-history-clear-yes"
            >
              {t("capture.history.clearYes")}
            </button>
            <button
              className="btn small ghost"
              onClick={() => setConfirmClear(false)}
            >
              {t("capture.history.clearNo")}
            </button>
          </>
        ) : (
          <button
            className="btn small ghost"
            onClick={() => setConfirmClear(true)}
            disabled={disabled}
            data-testid="capture-history-clear"
          >
            {t("capture.history.clear")}
          </button>
        )}
      </div>
      <div className="capture-history-grid">
        {data.items.map((item) => (
          <div
            key={item.id}
            className={`capture-history-item ${item.id === current ? "on" : ""}`}
          >
            <button
              className="capture-history-open"
              onClick={() => onOpen(item.id)}
              disabled={disabled}
              aria-current={item.id === current}
              title={t("capture.history.open")}
              data-testid="capture-history-item"
            >
              <img
                src={item.thumb}
                alt={t("capture.history.thumb", { time: when(item.created) })}
                loading="lazy"
              />
              <span className="capture-history-meta">
                <span>{when(item.created)}</span>
                {item.marks > 0 && (
                  <span className="capture-history-badge">
                    {t("capture.history.marks", { n: item.marks })}
                  </span>
                )}
              </span>
            </button>
            <button
              className="capture-history-del"
              onClick={async () => {
                await (await getApi()).capture_delete(item.id);
                onDeleted([item.id]);
                void load();
              }}
              disabled={disabled}
              aria-label={t("capture.history.delete")}
              title={t("capture.history.delete")}
            >
              ×
            </button>
          </div>
        ))}
      </div>
      {data.pages > 1 && (
        <nav
          className="pager"
          aria-label={t("capture.history.pages")}
          data-testid="capture-history-pager"
        >
          <button
            className="btn small ghost"
            onClick={() => setPage(page - 1)}
            disabled={page <= 1}
            aria-label={t("capture.history.prev")}
          >
            ‹
          </button>
          {pageList(page, data.pages).map((p, i) =>
            p === null ? (
              <span key={`gap${i}`} className="muted">
                …
              </span>
            ) : (
              <button
                key={p}
                className={`btn small ${p === page ? "primary" : "ghost"}`}
                onClick={() => setPage(p)}
                aria-current={p === page ? "page" : undefined}
              >
                {p}
              </button>
            ),
          )}
          <button
            className="btn small ghost"
            onClick={() => setPage(page + 1)}
            disabled={page >= data.pages}
            aria-label={t("capture.history.next")}
          >
            ›
          </button>
        </nav>
      )}
    </section>
  );
}
