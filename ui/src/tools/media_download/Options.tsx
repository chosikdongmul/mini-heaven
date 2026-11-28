// 다운로드 화면: 링크를 넣으면 제목·썸네일·길이를 먼저 보여 주고 형식을 고르게 한다.
// 복사해 둔 링크가 있으면 받을지 묻고, 처음 한 번은 권리 안내를 띄운다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t, tDynamic } from "../../i18n";
import { updateEnginesWithToast } from "../../lib/engineUpdate";
import { formatLength } from "../../lib/format";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import { setState, useStore } from "../../store";
import type { DownloadInfo } from "../../types";
import type { ToolOptionsProps } from "../index";

const NOTICE = "download_rights";
const EMPTY: string[] = [];

function RightsNotice() {
  const seen = useStore((s) => s.settings?.notices_seen ?? EMPTY);
  if (seen.includes(NOTICE)) return null;
  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="rights-title"
      data-testid="rights-notice"
    >
      <div className="modal">
        <h3 id="rights-title">{t("notice.rights.title")}</h3>
        <p>{t("notice.rights.body")}</p>
        <button
          className="btn primary"
          autoFocus
          onClick={() =>
            void getApi()
              .then((api) => api.mark_notice(NOTICE))
              .then((settings) => setState({ settings }))
          }
          data-testid="rights-ok"
        >
          {t("notice.rights.ok")}
        </button>
      </div>
    </div>
  );
}

export function DownloadOptions({
  tool,
  values,
  onChange,
  disabled,
}: ToolOptionsProps) {
  const url = String(values.url ?? "");
  const [text, setText] = useState(url);
  const [info, setInfo] = useState<DownloadInfo | null>(null);
  const [loading, setLoading] = useState(false);
  const [clip, setClip] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [updating, setUpdating] = useState(false);

  useEffect(() => setText(url), [url]);

  // 화면을 열 때 복사해 둔 링크가 있으면 제안
  useEffect(() => {
    void getApi()
      .then((api) => api.clipboard_url())
      .then((found) => found && found !== url && setClip(found));
    // 처음 열 때 한 번만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 링크가 바뀌면 정보 읽기
  useEffect(() => {
    if (!url) {
      setInfo(null);
      return;
    }
    let alive = true;
    setLoading(true);
    const timer = window.setTimeout(async () => {
      const result = await (await getApi()).download_info(url);
      if (!alive) return;
      setInfo(result);
      setLoading(false);
      if (result.url && result.url !== url) onChange("url", result.url);
      if (result.kind === "playlist") onChange("playlist", true);
      onChange("live", !!result.live); // 실시간 방송이면 '지금부터 녹화'
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // onChange 는 그릴 때마다 새로 만들어진다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, retry]);

  const commit = (value: string) => {
    const v = value.trim();
    if (v !== url) onChange("url", v);
  };

  const isPlaylist = info?.kind === "playlist";
  const isLive = !!info?.live;
  // 실시간 방송은 재생목록·자막·썸네일·H.264 바꾸기가 필요 없다
  const LIVE_HIDE = ["playlist", "subtitles", "thumbnail", "h264"];
  const shown = tool.options.filter(
    (o) =>
      o.id !== "url" &&
      (o.id !== "playlist" || (!isPlaylist && !!info?.in_playlist)) &&
      !(isLive && LIVE_HIDE.includes(o.id)),
  );
  const liveJob = useStore((s) =>
    Object.values(s.jobs).find((j) => j.tool_id === "media_download" && j.state === "running" && !!j.options.live),
  );
  const maxHeight = info?.heights?.[0];
  const wanted =
    values.format === "mp4" && values.quality !== "best"
      ? Number(values.quality)
      : null;

  return (
    <div className="download" data-testid="download">
      <RightsNotice />

      {clip && (
        <div className="suggest" data-testid="clip-suggest">
          <Icon name="download" size={18} />
          <span className="suggest-text">
            {t("download.clipAsk")} <span className="muted">{clip}</span>
          </span>
          <button
            className="btn primary small"
            onClick={() => {
              onChange("url", clip);
              setClip(null);
            }}
            data-testid="clip-use"
          >
            {t("download.clipUse")}
          </button>
          <button
            className="icon-btn"
            onClick={() => setClip(null)}
            aria-label={t("common.close")}
          >
            <Icon name="close" size={16} />
          </button>
        </div>
      )}

      <label className="search link-field">
        <Icon name="download" />
        <input
          value={text}
          placeholder={t("download.placeholder")}
          onChange={(e) => setText(e.target.value)}
          onBlur={(e) => commit(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && commit(e.currentTarget.value)}
          onPaste={(e) => {
            const pasted = e.clipboardData.getData("text");
            if (pasted) {
              e.preventDefault();
              setText(pasted.trim());
              commit(pasted);
            }
          }}
          disabled={disabled}
          aria-label={t("download.placeholder")}
          data-testid="link-input"
        />
        {text && (
          <button
            className="icon-btn"
            onClick={() => onChange("url", "")}
            disabled={disabled}
            aria-label={t("download.clear")}
          >
            <Icon name="close" size={16} />
          </button>
        )}
      </label>

      {loading && <p className="muted">{t("download.loading")}</p>}

      {!loading && info?.error && (
        <div className="error-box" data-testid="info-error">
          <strong>
            {tDynamic(
              `error.${info.error}.title`,
              info as Record<string, unknown>,
              "error.dl_failed.title",
            )}
          </strong>
          <p>
            {tDynamic(
              `error.${info.error}.hint`,
              info as Record<string, unknown>,
              "error.dl_failed.hint",
            )}
          </p>
          {info.update_retry && (
            <button
              className="btn small"
              disabled={updating}
              onClick={async () => {
                setUpdating(true);
                await updateEnginesWithToast();
                setUpdating(false);
                setRetry((n) => n + 1);
              }}
            >
              {updating
                ? t("settings.engines.updating")
                : t("download.retryInfo")}
            </button>
          )}
        </div>
      )}

      {!loading && info && !info.error && (
        <div className="media-card" data-testid="info-card">
          {info.thumbnail && (
            <img
              className="media-thumb"
              src={info.thumbnail}
              alt=""
              referrerPolicy="no-referrer"
            />
          )}
          <div className="media-card-text">
            <strong className="media-title">
              {isLive && (
                <span className="live-badge" data-testid="live-badge">
                  {t("download.liveBadge")}
                </span>
              )}
              {info.title}
            </strong>
            <span className="muted">
              {info.channel}
              {isPlaylist
                ? ` · ${t("download.playlist", { count: info.count ?? 0 })}`
                : info.duration
                  ? ` · ${formatLength(info.duration)}`
                  : ""}
            </span>
            {isPlaylist && (
              <ul className="entry-list">
                {info.entries?.map((e, i) => (
                  <li key={i} className="muted">
                    {e.title}
                  </li>
                ))}
                {(info.count ?? 0) > (info.entries?.length ?? 0) && (
                  <li className="muted">
                    {t("download.more", {
                      count: (info.count ?? 0) - (info.entries?.length ?? 0),
                    })}
                  </li>
                )}
              </ul>
            )}
            {isLive && <span className="muted small-hint">{t("download.liveHint")}</span>}
            {info.upcoming && <span className="note">{t("download.upcoming")}</span>}
            {wanted && maxHeight && maxHeight < wanted && (
              <span className="note">
                {t("download.maxHeight", { height: maxHeight })}
              </span>
            )}
          </div>
        </div>
      )}

      {isPlaylist && (
        <p className="muted">
          {t("download.playlistAll", { count: info?.count ?? 0 })}
        </p>
      )}
      {liveJob && (
        <div className="row live-stop" data-testid="live-recording">
          <span className="live-dot" aria-hidden="true" />
          <span>{t("download.liveRecording")}</span>
          <button
            className="btn primary"
            onClick={() => void getApi().then((api) => api.live_stop(liveJob.id))}
            data-testid="live-stop"
          >
            {t("download.liveStop")}
          </button>
        </div>
      )}
      <OptionsForm
        options={shown}
        values={values}
        onChange={onChange}
        disabled={disabled}
      />
      <SaveFolder disabled={disabled} />
    </div>
  );
}

/** 받은 파일을 저장할 폴더: 바꾸면 다음에도 그 폴더에 저장한다(설정 download_folder). */
function SaveFolder({ disabled }: { disabled: boolean }) {
  const chosen = useStore((s) => s.settings?.download_folder ?? "");
  const [folder, setFolder] = useState("");
  useEffect(() => {
    void getApi()
      .then((api) => api.download_folder())
      .then(setFolder);
  }, [chosen]);
  const save = async (value: string) =>
    setState({
      settings: await (await getApi()).set_settings({ download_folder: value }),
    });
  return (
    <div className="option-row">
      <span className="option-label">{t("download.saveTo")}</span>
      <div className="row folder-row">
        <code className="path" data-testid="dl-folder">
          {folder}
        </code>
        <button
          className="btn small"
          onClick={async () => {
            const picked = await (await getApi()).pick_folder();
            if (picked) await save(picked);
          }}
          disabled={disabled}
          data-testid="dl-folder-pick"
        >
          {t("download.saveToPick")}
        </button>
        {chosen && (
          <button
            className="link-btn"
            onClick={() => void save("")}
            disabled={disabled}
          >
            {t("download.saveToReset")}
          </button>
        )}
      </div>
    </div>
  );
}
