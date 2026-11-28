// 음성 읽기: 글을 쓰거나(또는 TXT 넣기), 윈도우 목소리와 보이스 모델을 고르고, 미리 들어 본 뒤 만든다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import { t, tDynamic } from "../../i18n";
import { OptionsForm } from "../../shell/OptionsForm";
import type { TtsVoice, VoiceModelInfo } from "../../types";
import type { ToolOptionsProps } from "../index";

/** 자연스러운 한국어 목소리(Supertonic 3): 여자 1~5, 남자 1~5 */
const NATURAL = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"];

export function TextSpeakOptions({ tool, inputs, values, onChange, disabled }: ToolOptionsProps) {
  const [voices, setVoices] = useState<TtsVoice[]>([]);
  const [models, setModels] = useState<VoiceModelInfo[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const file = inputs[0];

  useEffect(() => {
    void getApi().then(async (api) => {
      setVoices(await api.tts_voices());
      setModels(await api.voice_models());
    });
  }, []);

  useEffect(() => {
    if (!file) return;
    void getApi()
      .then((api) => api.read_text(file.path))
      .then((text) => text !== null && onChange("text", text));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [file]);

  const text = String(values.text ?? "");
  const pitch = Math.round(Number(values.pitch ?? 0)) || 0;
  const indexRate = Math.round(Number(values.index_rate ?? 0.75) * 100);
  const chosen = models.find((m) => m.name === values.voice_model);

  const addModel = async () => {
    setMessage(null);
    let r: Awaited<ReturnType<Awaited<ReturnType<typeof getApi>>["voice_model_add"]>>;
    try {
      r = await (await getApi()).voice_model_add();
    } catch {
      setMessage(t("voice.error.dialog")); // 파일 고르기 창을 못 열었을 때도 반응이 있게
      return;
    }
    if (r.error && r.error !== "canceled") setMessage(tDynamic(`voice.error.${r.error}`, { name: r.name ?? "" }, "voice.error.model_not_rvc"));
    if (r.name && !r.error) {
      setModels(await (await getApi()).voice_models());
      onChange("voice_model", r.name);
      if (r.index_added) setMessage(t("voice.indexAdded", { name: r.name }));
      else if (r.index_error) setMessage(t("voice.addedNoIndex", { name: r.name }));
      else setMessage(t(r.has_index ? "voice.addedWithIndex" : "voice.added", { name: r.name }));
    }
  };

  const removeModel = async (name: string) => {
    setModels(await (await getApi()).voice_model_remove(name));
    if (values.voice_model === name) onChange("voice_model", "");
  };

  const listen = async () => {
    setBusy(true);
    setMessage(null);
    setPreview(null);
    try {
      const r = await (await getApi()).tts_preview(values);
      if (r.url) setPreview(r.url);
      else setMessage(tDynamic(`voice.error.${r.error}`, {}, "voice.error.tts_failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="speak-options">
      <textarea
        className="speak-text"
        value={text}
        onChange={(e) => onChange("text", e.target.value)}
        placeholder={t("voice.placeholder")}
        aria-label={t("voice.placeholder")}
        disabled={disabled}
        data-testid="speak-text"
      />
      <p className="muted speak-count">{t("voice.count", { n: text.length.toLocaleString() })}</p>

      <div className="option-row">
        <label htmlFor="speak-voice" className="option-label">
          {t("voice.base")}
        </label>
        <select
          id="speak-voice"
          value={String(values.voice || "st:F1")}
          onChange={(e) => onChange("voice", e.target.value)}
          disabled={disabled}
          data-testid="speak-voice"
        >
          <optgroup label={t("voice.naturalGroup")}>
            {NATURAL.map((v) => (
              <option key={v} value={`st:${v}`}>
                {t(v.startsWith("F") ? "voice.female" : "voice.male", { n: v.slice(1) })}
              </option>
            ))}
          </optgroup>
          <optgroup label={t("voice.windowsGroup")}>
            {voices.map((v) => (
              <option key={v.name} value={v.name}>
                {v.name} ({v.lang})
              </option>
            ))}
          </optgroup>
        </select>
      </div>

      <div className="option-row">
        <label htmlFor="speak-model" className="option-label">
          {t("voice.model")}
          <span className="muted option-help">{t("voice.modelHelp")}</span>
        </label>
        <div className="row speak-model-row">
          <select
            id="speak-model"
            value={String(values.voice_model ?? "")}
            onChange={(e) => onChange("voice_model", e.target.value)}
            disabled={disabled}
            data-testid="speak-model"
          >
            <option value="">{t("voice.noModel")}</option>
            {models.map((m) => (
              <option key={m.name} value={m.name}>
                {m.name}
              </option>
            ))}
          </select>
          <button className="btn small" onClick={() => void addModel()} disabled={disabled} data-testid="speak-add-model">
            {t("voice.addModel")}
          </button>
          {values.voice_model ? (
            <button className="btn small ghost" onClick={() => void removeModel(String(values.voice_model))} disabled={disabled}>
              {t("voice.removeModel")}
            </button>
          ) : null}
        </div>
      </div>
      {values.voice_model ? (
        <>
          <div className="option-row">
            <label htmlFor="speak-pitch" className="option-label">
              {t("voice.pitch")}
              <span className="muted option-help">{t("voice.pitchHelp")}</span>
            </label>
            <div className="row speak-pitch">
              <span className="muted">{t("voice.lower")}</span>
              <input
                id="speak-pitch"
                type="range"
                min={-12}
                max={12}
                step={1}
                value={pitch}
                onChange={(e) => onChange("pitch", Number(e.target.value))}
                disabled={disabled}
                data-testid="speak-pitch"
              />
              <span className="muted">{t("voice.higher")}</span>
              <span className="speak-pitch-value" data-testid="speak-pitch-value">
                {pitch === 0 ? t("voice.pitchSame") : t("voice.pitchValue", { n: pitch > 0 ? `+${pitch}` : pitch })}
              </span>
              {pitch !== 0 && (
                <button className="link-btn" onClick={() => onChange("pitch", 0)} disabled={disabled}>
                  {t("voice.pitchReset")}
                </button>
              )}
            </div>
          </div>
          <div className="option-row">
            <label htmlFor="speak-index" className="option-label">
              {t("voice.index")}
              <span className="muted option-help">{t("voice.indexHelp")}</span>
            </label>
            {chosen?.has_index ? (
              <div className="row speak-pitch">
                <span className="muted">{t("voice.indexLow")}</span>
                <input
                  id="speak-index"
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={indexRate}
                  onChange={(e) => onChange("index_rate", Number(e.target.value) / 100)}
                  disabled={disabled}
                  data-testid="speak-index"
                />
                <span className="muted">{t("voice.indexHigh")}</span>
                <span className="speak-pitch-value" data-testid="speak-index-value">
                  {t("voice.percent", { n: indexRate })}
                </span>
              </div>
            ) : (
              <span className="muted" data-testid="speak-no-index">
                {t("voice.noIndex")}
              </span>
            )}
          </div>
          <p className="muted speak-note">{t("voice.consent")}</p>
        </>
      ) : null}

      <OptionsForm options={tool.options} values={values} onChange={onChange} disabled={disabled} />

      <div className="row speak-preview">
        <button className="btn" onClick={() => void listen()} disabled={disabled || busy || !text.trim()} data-testid="speak-preview">
          {busy ? t("voice.previewing") : t("voice.preview")}
        </button>
        {preview && <audio src={preview} controls autoPlay data-testid="speak-audio" />}
      </div>
      {message && (
        <p className="note" data-testid="speak-message">
          {message}
        </p>
      )}
    </div>
  );
}
