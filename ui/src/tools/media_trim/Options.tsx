// 자르기 화면: 위에 미리보기 플레이어, 아래에 타임라인(영상은 썸네일 띠, 음원은 파형).
// 구간 손잡이를 끌거나 시간을 직접 입력한다. 단축키: Space 재생, I 시작점, O 끝점, ←→ 1초 이동.
// 타임라인을 누르거나 위 화살표를 끌면 재생 위치가 옮겨진다. 재생은 남길 구간만 이어서(잘릴 곳은 건너뜀).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { t } from "../../i18n";
import { formatClock, parseClock } from "../../lib/format";
import { Icon } from "../../shell/Icon";
import { isVisible, OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";
import { useMedia } from "../shared/useMedia";

type Segment = [number, number];
const MIN_LEN = 0.1;
const round = (v: number) => Math.round(v * 100) / 100;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

function ClockInput({ value, onCommit, label, disabled, testId }: { value: number; onCommit: (v: number) => void; label: string; disabled: boolean; testId?: string }) {
  const [text, setText] = useState(formatClock(value));
  useEffect(() => setText(formatClock(value)), [value]);
  const commit = () => {
    const parsed = parseClock(text);
    if (parsed === null) setText(formatClock(value));
    else onCommit(parsed);
  };
  return (
    <input
      type="text"
      className="clock-input"
      value={text}
      aria-label={label}
      disabled={disabled}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && (e.currentTarget as HTMLInputElement).blur()}
      data-testid={testId}
    />
  );
}

export function TrimOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const file = inputs[0];
  const media = useMedia(file?.path);
  const duration = media.info?.duration ?? 0;
  const segments = useMemo(() => (Array.isArray(values.segments) ? (values.segments as Segment[]) : []), [values.segments]);
  const [active, setActive] = useState(0);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [unplayable, setUnplayable] = useState(false);
  const player = useRef<HTMLMediaElement | null>(null);
  const timeline = useRef<HTMLDivElement>(null);
  const stopAt = useRef<number | null>(null);
  const drag = useRef<{ i: number; edge: "start" | "end" } | null>(null);
  const scrubbing = useRef(false);
  // 재생 중에는 잘려 나갈 곳을 건너뛴다(구간 하나만 재생할 때는 끈다)
  const previewRef = useRef(false);
  const segsRef = useRef<Segment[]>([]);
  segsRef.current = segments;

  const setSegments = useCallback((list: Segment[]) => onChange("segments", list.map(([s, e]) => [round(s), round(e)])), [onChange]);

  // 새 파일이면 전체를 구간 하나로 시작한다
  useEffect(() => {
    if (!file || !duration) return;
    if (values.segments_for !== file.path) {
      onChange("segments_for", file.path);
      setSegments([[0, duration]]);
      setActive(0);
      setTime(0);
    }
  }, [file, duration, values.segments_for, onChange, setSegments]);

  useEffect(() => setUnplayable(false), [media.url]);

  // 재생 중에는 화면 주사율로 재생 위치를 따라간다
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const tick = () => {
      const el = player.current;
      if (el) {
        if (previewRef.current && !el.seeking) {
          const now = el.currentTime;
          const list = segsRef.current;
          if (!list.some(([s, e]) => now >= s - 0.02 && now < e)) {
            const next = list.find(([s]) => s > now);
            if (next) el.currentTime = next[0];
            else {
              el.pause();
              previewRef.current = false;
            }
          }
        }
        setTime(el.currentTime);
        if (stopAt.current !== null && el.currentTime >= stopAt.current) {
          el.pause();
          stopAt.current = null;
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing]);

  const seek = useCallback(
    (to: number) => {
      const v = clamp(to, 0, duration);
      setTime(v);
      if (player.current && !unplayable) player.current.currentTime = v;
    },
    [duration, unplayable],
  );

  // 재생: 지금 위치부터 남길 구간만 이어서. 잘릴 곳에 있으면 다음 구간으로, 끝까지 왔으면 처음 구간부터
  const togglePlay = useCallback(() => {
    const el = player.current;
    if (!el || unplayable) return;
    if (!el.paused) {
      el.pause();
      return;
    }
    stopAt.current = null;
    const list = segsRef.current;
    if (list.length) {
      const now = el.currentTime;
      if (!list.some(([s, e]) => now >= s && now < e - 0.05)) {
        const next = list.find(([s]) => s > now);
        el.currentTime = next ? next[0] : list[0][0];
      }
      previewRef.current = true;
    }
    void el.play();
  }, [unplayable]);

  const playSegment = (i: number) => {
    const el = player.current;
    if (!el || unplayable) return;
    setActive(i);
    previewRef.current = false;
    el.currentTime = segments[i][0];
    stopAt.current = segments[i][1];
    void el.play();
  };

  // 이웃 구간과 겹치지 않게 한쪽 끝을 옮긴다
  const moveEdge = useCallback(
    (i: number, edge: "start" | "end", to: number) => {
      const list = segments.map((s) => [...s] as Segment);
      const [s, e] = list[i];
      const prevEnd = i > 0 ? list[i - 1][1] : 0;
      const nextStart = i < list.length - 1 ? list[i + 1][0] : duration;
      if (edge === "start") {
        list[i][0] = clamp(to, prevEnd, e - MIN_LEN);
      } else {
        list[i][1] = clamp(to, s + MIN_LEN, nextStart);
      }
      setSegments(list);
    },
    [segments, duration, setSegments],
  );

  // I / O: 지금 위치를 시작점·끝점으로. 반대쪽을 넘으면 반대쪽도 함께 민다
  const setEdgeHere = useCallback(
    (edge: "start" | "end") => {
      if (!segments.length) return;
      const i = Math.min(active, segments.length - 1);
      const list = segments.map((s) => [...s] as Segment);
      const prevEnd = i > 0 ? list[i - 1][1] : 0;
      const nextStart = i < list.length - 1 ? list[i + 1][0] : duration;
      const here = clamp(time, prevEnd, nextStart);
      if (edge === "start") {
        list[i][0] = Math.min(here, nextStart - MIN_LEN);
        if (list[i][1] - list[i][0] < MIN_LEN) list[i][1] = Math.min(nextStart, list[i][0] + 1);
      } else {
        list[i][1] = Math.max(here, prevEnd + MIN_LEN);
        if (list[i][1] - list[i][0] < MIN_LEN) list[i][0] = Math.max(prevEnd, list[i][1] - 1);
      }
      setSegments(list);
    },
    [segments, active, time, duration, setSegments],
  );

  // 빈 곳에 새 구간: 지금 위치가 빈 곳이면 거기서, 아니면 가장 넓은 빈 곳에
  const gaps = useMemo(() => {
    const result: Segment[] = [];
    let cursor = 0;
    for (const [s, e] of segments) {
      if (s - cursor >= 0.3) result.push([cursor, s]);
      cursor = e;
    }
    if (duration - cursor >= 0.3) result.push([cursor, duration]);
    return result;
  }, [segments, duration]);

  const addSegment = () => {
    if (!gaps.length) return;
    const here = gaps.find(([s, e]) => time >= s && time < e - 0.3);
    const [gs, ge] = here ?? gaps.reduce((a, b) => (b[1] - b[0] > a[1] - a[0] ? b : a));
    const start = here ? time : gs;
    const seg: Segment = [start, Math.min(ge, start + 5)];
    const list = [...segments, seg].sort((a, b) => a[0] - b[0]);
    setSegments(list);
    setActive(list.indexOf(seg));
  };

  const removeSegment = (i: number) => {
    setSegments(segments.filter((_, j) => j !== i));
    setActive(Math.max(0, Math.min(active, segments.length - 2)));
  };

  // 단축키
  useEffect(() => {
    if (disabled || !file) return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest("input, textarea, select") || e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.code === "Space") {
        e.preventDefault();
        togglePlay();
      } else if (e.key === "i" || e.key === "I") {
        setEdgeHere("start");
      } else if (e.key === "o" || e.key === "O") {
        setEdgeHere("end");
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        seek(time - 1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        seek(time + 1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [disabled, file, togglePlay, setEdgeHere, seek, time]);

  const timeAt = (clientX: number) => {
    const r = timeline.current!.getBoundingClientRect();
    return clamp((clientX - r.left) / r.width, 0, 1) * duration;
  };

  const otherOptions = tool.options.filter((o) => o.id !== "output" || segments.length > 1);
  // 영상 편집처럼 구간만 빌려 쓰면 아래 옵션 칸('고를 옵션이 없어요')을 그리지 않는다
  const hasOther = otherOptions.some((o) => isVisible(o, values));
  const total = segments.reduce((sum, [s, e]) => sum + e - s, 0);
  const pct = (v: number) => `${duration ? (v / duration) * 100 : 0}%`;
  // 잘려 나갈 곳(구간 밖)은 어둡게 빗금으로
  const cuts: Segment[] = [];
  {
    let cursor = 0;
    for (const [s, e] of segments) {
      if (s > cursor + 0.01) cuts.push([cursor, s]);
      cursor = e;
    }
    if (duration > cursor + 0.01) cuts.push([cursor, duration]);
  }

  if (!file) {
    return (
      <>
        <p className="muted trim-empty">{t("trim.needFile")}</p>
        {hasOther && <OptionsForm options={otherOptions} values={values} onChange={onChange} disabled={disabled} />}
      </>
    );
  }

  const Player = media.info?.has_video ? "video" : "audio";

  return (
    <div className="trim" data-testid="trim">
      {media.info?.has_video && (
        <div className="player-box">
          {media.url && (
            <video
              ref={(el) => {
                player.current = el;
              }}
              className="player"
              src={media.url}
              preload="auto"
              onPlay={() => setPlaying(true)}
              onPause={() => {
                setPlaying(false);
                if (player.current) setTime(player.current.currentTime);
              }}
              onError={() => setUnplayable(true)}
              data-testid="player"
            />
          )}
          {unplayable && <div className="player-note">{t("trim.noPreview")}</div>}
        </div>
      )}
      {Player === "audio" && media.url && (
        <audio
          ref={(el) => {
            player.current = el;
          }}
          src={media.url}
          preload="auto"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onError={() => setUnplayable(true)}
          data-testid="player"
        />
      )}

      <div className="trim-controls">
        <button className="btn" onClick={togglePlay} disabled={unplayable || !media.url} aria-label={playing ? t("trim.pause") : t("trim.play")} data-testid="trim-play">
          <Icon name={playing ? "pause" : "play"} size={18} filled />
          {playing ? t("trim.pause") : t("trim.play")}
        </button>
        <span className="clock" data-testid="trim-clock">
          <ClockInput value={time} label={t("trim.nowLabel")} disabled={!duration} onCommit={seek} testId="trim-now" />
          <span className="muted">/ {formatClock(duration)}</span>
        </span>
        <span className="spacer" />
        <button className="btn ghost" onClick={() => setEdgeHere("start")} disabled={disabled || !duration}>
          {t("trim.setStart")}
        </button>
        <button className="btn ghost" onClick={() => setEdgeHere("end")} disabled={disabled || !duration}>
          {t("trim.setEnd")}
        </button>
      </div>

      <div
        className={`timeline ${media.info?.has_video ? "video" : "audio"}`}
        onPointerDown={(e) => {
          if (!duration) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          scrubbing.current = true;
          // 화살표를 잡았으면 그 자리 그대로 두고 끌기만
          if (!(e.target as HTMLElement).closest(".playhead-grip")) seek(timeAt(e.clientX));
        }}
        onPointerMove={(e) => scrubbing.current && seek(timeAt(e.clientX))}
        onPointerUp={() => {
          scrubbing.current = false;
        }}
        onPointerCancel={() => {
          scrubbing.current = false;
        }}
        role="slider"
        aria-label={t("trim.timeline")}
        aria-valuemin={0}
        aria-valuemax={Math.round(duration * 10) / 10}
        aria-valuenow={Math.round(time * 10) / 10}
        data-testid="timeline"
      >
        <div className="timeline-track" ref={timeline}>
        {media.thumbs && <img className="timeline-thumbs" src={media.thumbs} alt="" draggable={false} />}
        {!media.info?.has_video && media.peaks.length > 0 && (
          <svg className="waveform" viewBox={`0 0 ${media.peaks.length} 100`} preserveAspectRatio="none" aria-hidden="true">
            <path d={media.peaks.map((p, i) => `M${i} ${50 - p * 48}v${Math.max(1, p * 96)}h0.7v-${Math.max(1, p * 96)}z`).join("")} />
          </svg>
        )}
        {media.loading && <div className="timeline-loading muted">{t("trim.loading")}</div>}
        {cuts.map(([s, e]) => (
          <div key={`cut-${s}`} className="cut-zone" style={{ left: pct(s), width: pct(e - s) }} aria-hidden="true" />
        ))}
        {segments.map(([s, e], i) => (
          <div
            key={i}
            className={`segment ${i === active ? "active" : ""}`}
            style={{ left: pct(s), width: pct(e - s) }}
            onPointerDown={() => setActive(i)}
            data-testid={`segment-${i}`}
          >
            {(["start", "end"] as const).map((edge) => (
              <span
                key={edge}
                className={`handle ${edge}`}
                onPointerDown={(ev) => {
                  if (disabled) return;
                  ev.stopPropagation();
                  ev.currentTarget.setPointerCapture(ev.pointerId);
                  drag.current = { i, edge };
                  setActive(i);
                }}
                onPointerMove={(ev) => {
                  if (!drag.current) return;
                  const to = timeAt(ev.clientX);
                  moveEdge(drag.current.i, drag.current.edge, to);
                  seek(to);
                }}
                onPointerUp={() => {
                  drag.current = null;
                }}
                data-testid={`handle-${i}-${edge}`}
              />
            ))}
          </div>
        ))}
        <div className="playhead" style={{ left: pct(time) }} data-testid="playhead">
          <span className="playhead-grip" title={t("trim.nowLabel")} />
        </div>
        </div>
      </div>
      <p className="muted small-hint">{t("trim.shortcuts")}</p>

      <div className="segment-list">
        {segments.map(([s, e], i) => (
          <div key={i} className={`segment-row ${i === active ? "active" : ""}`} onClick={() => setActive(i)}>
            <span className="segment-name">{t("trim.segment", { n: i + 1 })}</span>
            <ClockInput value={s} label={t("trim.startLabel")} disabled={disabled} onCommit={(v) => moveEdge(i, "start", v)} testId={`seg-${i}-start`} />
            <span className="muted">~</span>
            <ClockInput value={e} label={t("trim.endLabel")} disabled={disabled} onCommit={(v) => moveEdge(i, "end", v)} testId={`seg-${i}-end`} />
            <span className="muted segment-len">{formatClock(e - s)}</span>
            <span className="spacer" />
            <button className="icon-btn" onClick={() => playSegment(i)} disabled={unplayable || !media.url} aria-label={t("trim.playSegment")} title={t("trim.playSegment")}>
              <Icon name="play" size={16} filled />
            </button>
            {segments.length > 1 && (
              <button className="icon-btn" onClick={() => removeSegment(i)} disabled={disabled} aria-label={t("trim.removeSegment")} title={t("trim.removeSegment")}>
                <Icon name="close" size={16} />
              </button>
            )}
          </div>
        ))}
        <div className="row">
          <button className="btn ghost" onClick={addSegment} disabled={disabled || !gaps.length} data-testid="add-segment">
            <Icon name="plus" size={16} />
            {t("trim.addSegment")}
          </button>
          {segments.length > 1 && <span className="muted">{t("trim.total", { time: formatClock(total) })}</span>}
        </div>
      </div>

      {hasOther && <OptionsForm options={otherOptions} values={values} onChange={onChange} disabled={disabled} />}
    </div>
  );
}
