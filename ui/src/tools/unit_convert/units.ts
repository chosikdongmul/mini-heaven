// 단위 표. 각 단위는 기준 단위(맨 앞 주석)로 바꾸는 배수. 이름은 ko.json 의 unit.<id>.
// 온도만 배수가 아니라 식으로 바꾼다.
export interface Unit {
  id: string;
  factor: number;
}

export interface UnitCategory {
  id: string;
  units: Unit[];
  /** 처음 고를 단위 */
  start: string;
}

export const CATEGORIES: UnitCategory[] = [
  {
    id: "length", // 미터
    start: "m",
    units: [
      { id: "mm", factor: 0.001 },
      { id: "cm", factor: 0.01 },
      { id: "m", factor: 1 },
      { id: "km", factor: 1000 },
      { id: "in", factor: 0.0254 },
      { id: "ft", factor: 0.3048 },
      { id: "yd", factor: 0.9144 },
      { id: "mi", factor: 1609.344 },
      { id: "nmi", factor: 1852 },
      { id: "ja", factor: 10 / 33 }, // 1자 = 10/33 m
      { id: "ri", factor: (1296 * 10) / 33 }, // 1리 = 1296자 ≈ 392.7 m
    ],
  },
  {
    id: "weight", // 킬로그램
    start: "kg",
    units: [
      { id: "mg", factor: 1e-6 },
      { id: "g", factor: 0.001 },
      { id: "kg", factor: 1 },
      { id: "t", factor: 1000 },
      { id: "oz", factor: 0.028349523125 },
      { id: "lb", factor: 0.45359237 },
      { id: "don", factor: 0.00375 },
      { id: "nyang", factor: 0.0375 },
      { id: "geun_meat", factor: 0.6 },
      { id: "geun_veg", factor: 0.375 },
      { id: "gwan", factor: 3.75 },
    ],
  },
  {
    id: "area", // 제곱미터
    start: "pyeong",
    units: [
      { id: "cm2", factor: 1e-4 },
      { id: "m2", factor: 1 },
      { id: "pyeong", factor: 400 / 121 }, // 1평 = 400/121 ㎡ ≈ 3.3058
      { id: "a", factor: 100 },
      { id: "ha", factor: 10000 },
      { id: "km2", factor: 1e6 },
      { id: "ft2", factor: 0.09290304 },
      { id: "acre", factor: 4046.8564224 },
    ],
  },
  {
    id: "volume", // 리터
    start: "l",
    units: [
      { id: "ml", factor: 0.001 },
      { id: "l", factor: 1 },
      { id: "m3", factor: 1000 },
      { id: "tsp", factor: 0.005 },
      { id: "tbsp", factor: 0.015 },
      { id: "cup", factor: 0.2 },
      { id: "floz", factor: 0.0295735295625 },
      { id: "gal", factor: 3.785411784 },
      { id: "doe", factor: 1.8039 },
      { id: "mal", factor: 18.039 },
    ],
  },
  {
    id: "temperature", // 섭씨(식으로 바꿈)
    start: "c",
    units: [
      { id: "c", factor: 1 },
      { id: "f", factor: 1 },
      { id: "k", factor: 1 },
    ],
  },
  {
    id: "time", // 초
    start: "min",
    units: [
      { id: "ms", factor: 0.001 },
      { id: "s", factor: 1 },
      { id: "min", factor: 60 },
      { id: "h", factor: 3600 },
      { id: "day", factor: 86400 },
      { id: "week", factor: 604800 },
      { id: "month", factor: 2629746 }, // 평균 한 달(30.44일)
      { id: "year", factor: 31556952 }, // 평균 1년(365.2425일)
    ],
  },
  {
    id: "speed", // 미터/초
    start: "kmh",
    units: [
      { id: "mps", factor: 1 },
      { id: "kmh", factor: 1 / 3.6 },
      { id: "mph", factor: 0.44704 },
      { id: "knot", factor: 1852 / 3600 },
    ],
  },
  {
    id: "data", // 바이트(윈도우처럼 1KB = 1024바이트)
    start: "gb",
    units: [
      { id: "bit", factor: 1 / 8 },
      { id: "byte", factor: 1 },
      { id: "kb", factor: 1024 },
      { id: "mb", factor: 1024 ** 2 },
      { id: "gb", factor: 1024 ** 3 },
      { id: "tb", factor: 1024 ** 4 },
    ],
  },
];

function toCelsius(v: number, from: string): number {
  if (from === "f") return ((v - 32) * 5) / 9;
  if (from === "k") return v - 273.15;
  return v;
}

function fromCelsius(c: number, to: string): number {
  if (to === "f") return (c * 9) / 5 + 32;
  if (to === "k") return c + 273.15;
  return c;
}

export function convert(category: UnitCategory, value: number, from: string, to: string): number {
  if (category.id === "temperature") return fromCelsius(toCelsius(value, from), to);
  const f = category.units.find((u) => u.id === from)!.factor;
  const g = category.units.find((u) => u.id === to)!.factor;
  return (value * f) / g;
}

/** "1,234.5" 처럼 쉼표가 섞여도 읽는다. 못 읽으면 null */
export function parseNumber(text: string): number | null {
  const clean = text.replace(/[,\s]/g, "");
  if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(clean)) return null;
  const v = Number(clean);
  return Number.isFinite(v) ? v : null;
}

/** 보기 좋게: 유효 숫자 10자리, 천 단위 쉼표, 아주 크거나 작으면 지수 */
export function formatNumber(v: number): string {
  if (v === 0) return "0";
  const abs = Math.abs(v);
  if (abs >= 1e15 || abs < 1e-6) return v.toExponential(4).replace("e+", "e");
  const rounded = Number(v.toPrecision(10));
  return rounded.toLocaleString("ko-KR", { maximumFractionDigits: 10 });
}

/** 초를 "1일 2시간 3분 4초"처럼 나눈 조각. [수, 단위 id] */
export function splitDuration(seconds: number): [number, string][] {
  let rest = Math.round(Math.abs(seconds));
  const parts: [number, string][] = [];
  for (const [id, size] of [["day", 86400], ["h", 3600], ["min", 60], ["s", 1]] as const) {
    const n = Math.floor(rest / size);
    rest -= n * size;
    if (n) parts.push([n, id]);
  }
  return parts;
}
