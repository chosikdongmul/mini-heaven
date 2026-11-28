// 볼륨 조절: 공통 옵션 + 미리 듣기(넣은 첫 파일을 바뀐 크기로 재생). 저장 결과와 같은 배율을 쓴다.
import { useEffect, useRef, useState } from "react";
import { t } from "../../i18n";
import { formatClock } from "../../lib/format";
import { Icon } from "../../shell/Icon";
import { OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";
import { useMedia } from "../shared/useMedia";

export function gainOf(values: Record<string, unknown>): number {
  if (values.unit === "db") return Math.pow(10, Number(values.db ?? 0) / 20);
  return Math.max(0, Number(values.percent ?? 100)) / 100;
}

interface Graph {
  ctx: AudioContext;
  gain: GainNode;
  limiter: DynamicsCompressorNode;
}

export function VolumeOptions(props: ToolOptionsProps) {
  const first = props.inputs[0];
  const media = useMedia(first?.path, false);
  const el = useRef<HTMLAudioElement>(null);
  const graph = useRef<Graph | null>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const gain = gainOf(props.values);
  const limiter = props.values.limiter !== false && gain > 1;

  // 배율을 바꾸면 듣는 중에도 바로 바뀐다
  useEffect(() => {
    const g = graph.current;
    if (!g) return;
    g.gain.gain.value = gain;
    g.gain.disconnect();
    g.gain.connect(limiter ? g.limiter : g.ctx.destination);
  }, [gain, limiter]);

  useEffect(() => () => void graph.current?.ctx.close(), []);

  const toggle = async () => {
    const audio = el.current;
    if (!audio) return;
    if (!graph.current) {
      const ctx = new AudioContext();
      const source = ctx.createMediaElementSource(audio);
      const g = ctx.createGain();
      const lim = ctx.createDynamicsCompressor();
      lim.threshold.value = -1;
      lim.knee.value = 0;
      lim.ratio.value = 20;
      lim.attack.value = 0.003;
      lim.release.value = 0.1;
      source.connect(g);
      lim.connect(ctx.destination);
      g.gain.value = gain;
      g.connect(limiter ? lim : ctx.destination);
      graph.current = { ctx, gain: g, limiter: lim };
    }
    await graph.current.ctx.resume();
    if (audio.paused) await audio.play();
    else audio.pause();
  };

  return (
    <>
      <OptionsForm options={props.tool.options} values={props.values} onChange={props.onChange} disabled={props.disabled} />
      {first && media.url && (
        <div className="preview-row">
          {/* video 파일도 audio 요소로 소리만 재생한다 */}
          <audio
            ref={el}
            src={media.url}
            crossOrigin="anonymous"
            preload="auto"
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
          />
          <button className="btn" onClick={() => void toggle()} data-testid="volume-preview">
            <Icon name={playing ? "pause" : "play"} size={18} filled />
            {playing ? t("volume.stop") : t("volume.preview")}
          </button>
          <span className="clock">
            {formatClock(time)} <span className="muted">/ {formatClock(media.info?.duration ?? 0)}</span>
          </span>
          <span className="muted">{t("volume.previewHelp", { name: first.name })}</span>
        </div>
      )}
    </>
  );
}
