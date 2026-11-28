import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { getApi, onBackendEvent } from "../bridge";
import { updateEnginesWithToast } from "../lib/engineUpdate";
import { t } from "../i18n";
import { updateSettings, useStore } from "../store";
import { findFont, findPalette, fontVariables, paletteVariables, type Mode } from "../theme/applyTheme";
import type { EngineInfo, FontPack, ModelInfo, Palette, Settings, ThemeMode } from "../types";
import { Icon } from "./Icon";

type Vars = CSSProperties;

/** 색 테마 고르기 카드: 그 테마 색으로 그린 작은 앱 화면(지금 글꼴·밝기·강조색으로) */
function PaletteCard({ palette, mode, accent, on, onPick }: { palette: Palette; mode: Mode; accent: string; on: boolean; onPick: () => void }) {
  return (
    <button role="radio" aria-checked={on} className={`look-option ${on ? "on" : ""}`} onClick={onPick} data-testid={`palette-${palette.id}`}>
      <span className="mini-app" style={paletteVariables(palette, mode, accent) as Vars}>
        <span className="mini-side">
          <span className="mini-nav on">{t("settings.preview.home")}</span>
          <span className="mini-nav">{t("settings.preview.video")}</span>
          <span className="mini-nav">{t("settings.preview.document")}</span>
        </span>
        <span className="mini-main">
          <span className="mini-title">{t("settings.preview.tool")}</span>
          <span className="mini-card">
            <span className="mini-file">{t("settings.preview.file")}</span>
            <span className="mini-muted">{t("settings.preview.size")}</span>
            <span className="mini-progress">
              <span />
            </span>
            <span className="mini-row">
              <span className="mini-done">{t("settings.preview.done")}</span>
              <span className="mini-btn">{t("settings.preview.run")}</span>
            </span>
          </span>
        </span>
      </span>
      <span className="look-caption">
        <span className="look-name">
          {palette.label}
          {on && <Icon name="check" size={16} />}
        </span>
        <span className="muted look-desc">{palette.desc}</span>
      </span>
    </button>
  );
}

/** 접어 둔 고르기 칸: 머리를 누르면 미리보기 카드 목록이 펼쳐진다(평소에는 지금 고른 것만 한 줄로) */
function LookPicker({ id, label, help, current, children }: { id: string; label: string; help: string; current: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`option-block look-picker ${open ? "open" : ""}`}>
      <button className="look-head" aria-expanded={open} onClick={() => setOpen(!open)} data-testid={`look-toggle-${id}`}>
        <span className="option-label">{label}</span>
        <span className="look-current">{current}</span>
        <Icon name="chevron" size={18} className={`chev ${open ? "open" : ""}`} />
      </button>
      {open && (
        <>
          <span className="muted option-help">{help}</span>
          {children}
        </>
      )}
    </div>
  );
}

/** 글꼴 고르기 카드: 그 글꼴로 그린 도구 화면 한 조각(지금 색 테마로) */
function FontCard({ font, on, onPick }: { font: FontPack; on: boolean; onPick: () => void }) {
  return (
    <button role="radio" aria-checked={on} className={`look-option ${on ? "on" : ""}`} onClick={onPick} data-testid={`font-${font.id}`} style={fontVariables(font) as Vars}>
      <span className="font-sample">
        <span className="font-sample-title">{t("settings.fontPreview.title")}</span>
        <span className="font-sample-body">{t("settings.fontPreview.sample")}</span>
        <span className="font-sample-num">{t("settings.fontPreview.number")}</span>
        <span className="font-sample-mono">{t("settings.fontPreview.path")}</span>
      </span>
      <span className="look-caption">
        <span className="look-name">
          {font.label}
          {on && <Icon name="check" size={16} />}
        </span>
        <span className="muted look-desc">{font.desc}</span>
      </span>
    </button>
  );
}

function Toggle({ label, help, value, onChange, testId }: { label: string; help?: string; value: boolean; onChange: (v: boolean) => void; testId?: string }) {
  return (
    <div className="option-row">
      <div className="option-label">
        {label}
        {help && <span className="muted option-help">{help}</span>}
      </div>
      <button
        role="switch"
        aria-checked={value}
        aria-label={label}
        className={`switch ${value ? "on" : ""}`}
        onClick={() => onChange(!value)}
        data-testid={testId}
      >
        <span />
      </button>
    </div>
  );
}

export function SettingsView() {
  const boot = useStore((s) => s.boot)!;
  const settings = useStore((s) => s.settings)!;
  const mode = useStore((s) => s.mode);
  const [engines, setEngines] = useState<EngineInfo[] | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [updating, setUpdating] = useState<string | null>(null);

  useEffect(() => {
    void getApi().then((api) => api.engine_status()).then(setEngines);
    void getApi().then((api) => api.models_status()).then(setModels);
    return onBackendEvent((event) => {
      if (event.kind === "engines") {
        setEngines(event.payload);
        void getApi().then((api) => api.models_status()).then(setModels);
      }
      if (event.kind === "engine_update") {
        const { engine, got, total } = event.payload;
        setUpdating(total ? `${engine} ${Math.round((got / total) * 100)}%` : engine);
      }
    });
  }, []);

  const set = (patch: Partial<Settings>) => void updateSettings(patch);
  const modes: ThemeMode[] = ["light", "dark", "system"];
  const palette = findPalette(boot.themes, settings.palette);
  const font = findFont(boot.themes, settings.font);
  const accentIds = ["theme", ...Object.keys(boot.themes.accents)];

  return (
    <div className="page settings" data-testid="settings">
      <header className="tool-head">
        <h1>{t("settings.title")}</h1>
      </header>

      <section className="panel">
        <h2>{t("settings.look")}</h2>
        <div className="option-rows">
          <div className="option-row">
            <div className="option-label">{t("settings.theme")}</div>
            <div className="segmented" role="radiogroup" aria-label={t("settings.theme")}>
              {modes.map((m) => (
                <button
                  key={m}
                  role="radio"
                  aria-checked={settings.theme === m}
                  className={settings.theme === m ? "on" : ""}
                  onClick={() => set({ theme: m })}
                  data-testid={`theme-${m}`}
                >
                  {t(`settings.theme.${m}`)}
                </button>
              ))}
            </div>
          </div>
          <LookPicker
            id="palette"
            label={t("settings.palette")}
            help={t("settings.paletteHelp")}
            current={
              <>
                {/* 지금 테마의 바탕·카드·강조색 견본 */}
                <span className="look-dots" style={paletteVariables(palette, mode, settings.accent) as Vars}>
                  <span className="dot-bg" />
                  <span className="dot-card" />
                  <span className="dot-accent" />
                </span>
                {palette.label}
              </>
            }
          >
            <div className="look-grid" role="radiogroup" aria-label={t("settings.palette")}>
              {boot.themes.palettes.map((p) => (
                <PaletteCard key={p.id} palette={p} mode={mode} accent={settings.accent} on={palette.id === p.id} onPick={() => set({ palette: p.id })} />
              ))}
            </div>
          </LookPicker>
          <div className="option-row">
            <div className="option-label">{t("settings.accent")}</div>
            <div className="swatches" role="radiogroup" aria-label={t("settings.accent")}>
              {accentIds.map((id) => {
                const label = id === "theme" ? t("settings.accent.theme") : boot.themes.accents[id].label;
                return (
                  <button
                    key={id}
                    role="radio"
                    aria-checked={settings.accent === id}
                    className={`swatch ${settings.accent === id ? "on" : ""}`}
                    onClick={() => set({ accent: id })}
                    title={label}
                    aria-label={label}
                    data-testid={`accent-${id}`}
                  >
                    {/* 견본 색은 테마 토큰 값을 그대로 쓴다 */}
                    <span style={{ background: palette[mode].accents[id].accent }} />
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
          <LookPicker id="font" label={t("settings.font")} help={t("settings.fontHelp")} current={<span className="look-font-name">{font.label}</span>}>
            <div className="look-grid fonts" role="radiogroup" aria-label={t("settings.font")}>
              {boot.themes.fonts.map((f) => (
                <FontCard key={f.id} font={f} on={font.id === f.id} onPick={() => set({ font: f.id })} />
              ))}
            </div>
          </LookPicker>
          <Toggle label={t("settings.character")} help={t("settings.characterHelp")} value={settings.character} onChange={(v) => set({ character: v })} testId="toggle-character" />
          <Toggle label={t("settings.motion")} help={t("settings.motionHelp")} value={settings.motion} onChange={(v) => set({ motion: v })} />
          <Toggle label={t("settings.sound")} help={t("settings.soundHelp")} value={settings.sound} onChange={(v) => set({ sound: v })} />
          <Toggle
            label={t("settings.captureHotkey")}
            help={t("settings.captureHotkeyHelp")}
            value={settings.capture_hotkey}
            onChange={(v) => set({ capture_hotkey: v })}
            testId="toggle-hotkey"
          />
        </div>
      </section>

      <section className="panel">
        <h2>{t("settings.output")}</h2>
        <p className="muted">{t("settings.output.help")}</p>
        <div className="segmented" role="radiogroup" aria-label={t("settings.output")}>
          {(["beside", "folder"] as const).map((m) => (
            <button key={m} role="radio" aria-checked={settings.output_mode === m} className={settings.output_mode === m ? "on" : ""} onClick={() => set({ output_mode: m })}>
              {t(`settings.output.${m}`)}
            </button>
          ))}
        </div>
        {settings.output_mode === "folder" && (
          <div className="row folder-row">
            <code className="path">{settings.output_folder || t("settings.output.none")}</code>
            <button
              className="btn"
              onClick={async () => {
                const folder = await (await getApi()).pick_folder();
                if (folder) set({ output_folder: folder });
              }}
            >
              {t("settings.output.pick")}
            </button>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>{t("settings.engines")}</h2>
        <p className="muted">{t("settings.engines.help")}</p>
        <table className="engine-table">
          <tbody>
            {(engines ?? []).map((e) => (
              <tr key={e.id}>
                <td>{e.name}</td>
                <td className={e.version ? "" : "muted"}>{e.version ?? t("settings.engines.missing")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="row">
          <button
            className="btn"
            disabled={updating !== null}
            onClick={async () => {
              setUpdating("");
              try {
                await updateEnginesWithToast();
              } finally {
                setUpdating(null);
              }
            }}
            data-testid="engine-update"
          >
            <Icon name="refresh" size={18} />
            {updating !== null ? t("settings.engines.updating") : t("settings.engines.update")}
          </button>
          <span className="muted">{updating ? updating : t("settings.engines.updateHelp")}</span>
        </div>
      </section>

      <section className="panel">
        <h2>{t("settings.models")}</h2>
        {models.some((m) => m.installed) ? (
          <table className="engine-table" data-testid="model-list">
            <tbody>
              {models
                .filter((m) => m.installed)
                .map((m) => (
                  <tr key={m.id}>
                    <td>{m.name}</td>
                    <td className="muted">{t("engines.size", { size: m.size_mb })}</td>
                    <td>
                      <button
                        className="btn ghost small"
                        onClick={async () => setModels(await (await getApi()).delete_model(m.id))}
                        data-testid={`delete-${m.id}`}
                      >
                        {t("settings.models.delete")}
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">{t("settings.models.empty")}</p>
        )}
      </section>

      <section className="panel">
        <h2>{t("settings.about")}</h2>
        <div className="about" data-testid="about">
          {boot.app.maker.mark && <img className="about-mark" src={boot.app.maker.mark} alt="" />}
          <div className="about-text">
            <strong>{boot.app.name}</strong>
            <span className="muted">{t("settings.version", { version: boot.app.version })}</span>
            <span data-testid="maker">{t("about.madeBy", { name: boot.app.maker.name })}</span>
          </div>
          <button className="btn small ghost" onClick={() => void getApi().then((api) => api.open_maker_page())}>
            {t("about.github")}
          </button>
        </div>
      </section>
    </div>
  );
}
