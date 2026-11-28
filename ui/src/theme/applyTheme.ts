// 테마 토큰(themes/*.json)을 CSS 변수 --mh-* 로 바꿔 문서에 건다.
// 화면 코드(styles.css, 컴포넌트)는 이 변수만 쓴다.
// 색은 색 테마(palettes.json) × 밝기 × 강조색, 글꼴은 글꼴 조합(fonts.json), 모양은 light/dark.json.
import type { FontPack, Palette, Settings, Themes } from "../types";

const kebab = (key: string) => key.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());

export type Mode = "light" | "dark";

export function resolveMode(settings: Settings, systemDark: boolean): Mode {
  return settings.theme === "system" ? (systemDark ? "dark" : "light") : settings.theme;
}

export function findPalette(themes: Themes, id: string): Palette {
  return themes.palettes.find((p) => p.id === id) ?? themes.palettes[0];
}

export function findFont(themes: Themes, id: string): FontPack {
  return themes.fonts.find((f) => f.id === id) ?? themes.fonts[0];
}

/** 색 변수만(미리보기 카드가 자기 영역에 따로 건다) */
export function paletteVariables(palette: Palette, mode: Mode, accent: string): Record<string, string> {
  const set = palette[mode];
  const vars: Record<string, string> = {};
  for (const [k, v] of Object.entries({ ...set.color, ...(set.accents[accent] ?? set.accents.theme) })) vars[`--mh-${kebab(k)}`] = v;
  return vars;
}

export function fontVariables(font: FontPack): Record<string, string> {
  return { "--mh-font": font.family, "--mh-font-num": font.num, "--mh-font-mono": font.mono };
}

export function themeVariables(themes: Themes, settings: Settings, mode: Mode): Record<string, string> {
  const vars = {
    ...paletteVariables(findPalette(themes, settings.palette), mode, settings.accent),
    ...fontVariables(findFont(themes, settings.font)),
  };
  for (const [k, v] of Object.entries(themes[mode].shape)) vars[`--mh-shape-${kebab(k)}`] = v;
  return vars;
}

export function applyTheme(themes: Themes, settings: Settings, systemDark: boolean): void {
  const mode = resolveMode(settings, systemDark);
  const root = document.documentElement;
  for (const [k, v] of Object.entries(themeVariables(themes, settings, mode))) root.style.setProperty(k, v);
  root.dataset.mode = mode;
  root.dataset.palette = findPalette(themes, settings.palette).id;
  root.dataset.motion = settings.motion ? "on" : "off";
  root.style.colorScheme = mode;
}

/** 창 맨 위 제목 줄(윈도우 기본 틀)도 같은 색으로: 왼쪽 메뉴 바탕에 이어지게 */
export function titlebarColors(themes: Themes, settings: Settings, systemDark: boolean) {
  const mode = resolveMode(settings, systemDark);
  const color = findPalette(themes, settings.palette)[mode].color;
  return { caption: color.sidebar, text: color.text, border: color.border, dark: mode === "dark" };
}
