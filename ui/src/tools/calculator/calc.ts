// 계산기 엔진: 수식을 직접 풀어서 계산한다(eval 을 쓰지 않음). 화면 문구가 없어 node 로도 바로 시험할 수 있다.
// 지원: + − × ÷ ^ ( ) ! % √ ² ³ π e Ans, 1.5E3(지수 표기), 함수 sin cos tan asin acos atan sinh cosh tanh ln log sqrt cbrt abs exp
// 2π·2(3)처럼 곱하기 기호를 빼도 된다. 닫는 괄호가 모자라면 끝에서 닫아 준다.
// 퍼센트: 50% = 0.5, 200+10% = 220, 200−10% = 180(더하기·빼기 뒤의 %는 앞 값의 %), 200×10% = 20

export type CalcError = "incomplete" | "syntax" | "divzero" | "domain" | "overflow";
export type CalcResult = { ok: true; value: number } | { ok: false; error: CalcError };
export type AngleMode = "deg" | "rad";

interface Val {
  v: number;
  pct?: boolean; // 바로 앞이 %로 끝난 값(더하기·빼기에서 앞 값의 % 로 쓴다)
}

type Tok = { k: "num"; v: number } | { k: "op"; v: string } | { k: "id"; v: string };

class Fail extends Error {
  code: CalcError;
  constructor(code: CalcError) {
    super(code);
    this.code = code; // node 로 바로 돌릴 수 있게 매개변수 속성(public code) 대신 직접 넣는다
  }
}

const FUNCS = ["asin", "acos", "atan", "sinh", "cosh", "tanh", "sin", "cos", "tan", "ln", "log", "sqrt", "cbrt", "abs", "exp"];
const NAMES = [...FUNCS, "ans", "pi", "e"].sort((a, b) => b.length - a.length); // 긴 이름부터(asin 이 sin 보다 먼저)

function tokenize(src: string): Tok[] {
  const s = src
    .replace(/[,\s]/g, "")
    .replace(/[×xX*]/g, "*")
    .replace(/[÷/]/g, "/")
    .replace(/[−–—]/g, "-")
    .replace(/π/g, "pi");
  const out: Tok[] = [];
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (/[0-9.]/.test(c)) {
      const m = /^(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?/.exec(s.slice(i));
      if (!m) throw new Fail("syntax");
      // "2e" 는 2×e, "2E3" 은 2000. 숫자 뒤 'e' 다음이 숫자일 때만 지수 표기
      out.push({ k: "num", v: Number(m[0]) });
      i += m[0].length;
      continue;
    }
    if ("+-*/^()!%√²³".includes(c)) {
      out.push({ k: "op", v: c });
      i += 1;
      continue;
    }
    if (c === "E" && /[0-9+-]/.test(s[i + 1] ?? "")) {
      // 단추 EXP 로 넣은 E 가 숫자와 떨어져 있을 때(예: "(2)E3")
      out.push({ k: "op", v: "*" }, { k: "num", v: 10 }, { k: "op", v: "^" });
      i += 1;
      continue;
    }
    const rest = s.slice(i).toLowerCase();
    const name = NAMES.find((n) => rest.startsWith(n));
    if (!name) throw new Fail("syntax");
    out.push({ k: "id", v: name });
    i += name.length;
  }
  return out;
}

function factorial(n: number): number {
  if (n < 0 || !Number.isInteger(n)) throw new Fail("domain");
  if (n > 170) throw new Fail("overflow");
  let r = 1;
  for (let k = 2; k <= n; k++) r *= k;
  return r;
}

function check(v: number): number {
  if (Number.isNaN(v)) throw new Fail("domain");
  if (!Number.isFinite(v)) throw new Fail("overflow");
  return v;
}

export function evaluate(expr: string, angle: AngleMode = "deg", ans = 0): CalcResult {
  let toks: Tok[];
  try {
    toks = tokenize(expr);
  } catch (e) {
    return { ok: false, error: e instanceof Fail ? e.code : "syntax" };
  }
  if (!toks.length) return { ok: false, error: "incomplete" };
  let p = 0;
  const peek = () => toks[p];
  const isOp = (v: string) => peek()?.k === "op" && peek()!.v === v;
  const toRad = (x: number) => (angle === "deg" ? (x * Math.PI) / 180 : x);
  const fromRad = (x: number) => (angle === "deg" ? (x * 180) / Math.PI : x);
  // 각도 계산에서 sin 180° 가 1e-16 처럼 나오지 않게 아주 작은 값은 0으로
  const clean = (x: number) => (Math.abs(x) < 1e-12 ? 0 : x);

  const callFn = (name: string, x: number): number => {
    switch (name) {
      case "sin":
        return clean(Math.sin(toRad(x)));
      case "cos":
        return clean(Math.cos(toRad(x)));
      case "tan": {
        const c = clean(Math.cos(toRad(x)));
        if (c === 0) throw new Fail("domain"); // tan 90°
        return clean(Math.sin(toRad(x)) / c);
      }
      case "asin":
      case "acos":
        if (x < -1 || x > 1) throw new Fail("domain");
        return fromRad(name === "asin" ? Math.asin(x) : Math.acos(x));
      case "atan":
        return fromRad(Math.atan(x));
      case "sinh":
        return Math.sinh(x);
      case "cosh":
        return Math.cosh(x);
      case "tanh":
        return Math.tanh(x);
      case "ln":
        if (x <= 0) throw new Fail("domain");
        return Math.log(x);
      case "log":
        if (x <= 0) throw new Fail("domain");
        return Math.log10(x);
      case "sqrt":
        if (x < 0) throw new Fail("domain");
        return Math.sqrt(x);
      case "cbrt":
        return Math.cbrt(x);
      case "abs":
        return Math.abs(x);
      case "exp":
        return Math.exp(x);
    }
    throw new Fail("syntax");
  };

  const startsPrimary = () => {
    const t = peek();
    return !!t && (t.k === "num" || t.k === "id" || (t.k === "op" && (t.v === "(" || t.v === "√")));
  };

  function primary(): Val {
    const t = peek();
    if (!t) throw new Fail("incomplete");
    if (t.k === "num") {
      p++;
      return { v: t.v };
    }
    if (t.k === "id") {
      p++;
      if (t.v === "pi") return { v: Math.PI };
      if (t.v === "e") return { v: Math.E };
      if (t.v === "ans") return { v: ans };
      // 함수: 괄호가 있으면 괄호 안, 없으면 바로 뒤 값 하나(sin30)
      const arg = isOp("(") ? group() : power();
      return { v: check(callFn(t.v, arg.v)) };
    }
    if (t.v === "(") return group();
    if (t.v === "√") {
      p++;
      const x = unary().v;
      if (x < 0) throw new Fail("domain");
      return { v: Math.sqrt(x) };
    }
    throw new Fail(t.v === ")" ? "syntax" : "incomplete");
  }

  function group(): Val {
    p++; // (
    if (isOp(")")) throw new Fail("syntax");
    const v = add();
    if (isOp(")")) p++;
    else if (peek()) throw new Fail("syntax"); // 끝이면 닫는 괄호를 채워 준다
    return { v: v.v };
  }

  function postfix(): Val {
    let x = primary();
    for (;;) {
      if (isOp("!")) {
        p++;
        x = { v: factorial(x.v) };
      } else if (isOp("%")) {
        p++;
        x = { v: x.v / 100, pct: true };
      } else if (isOp("²")) {
        p++;
        x = { v: check(x.v ** 2) };
      } else if (isOp("³")) {
        p++;
        x = { v: check(x.v ** 3) };
      } else return x;
    }
  }

  function power(): Val {
    const base = postfix();
    if (!isOp("^")) return base;
    p++;
    const exp = unary(); // 오른쪽부터: 2^3^2 = 2^9
    const v = base.v ** exp.v;
    return { v: check(v) };
  }

  function unary(): Val {
    if (isOp("-")) {
      p++;
      const x = unary();
      return { v: -x.v, pct: x.pct };
    }
    if (isOp("+")) {
      p++;
      return unary();
    }
    return power();
  }

  function mul(): Val {
    let x = unary();
    for (;;) {
      if (isOp("*") || isOp("/")) {
        const op = toks[p++].v;
        const y = unary();
        if (op === "/") {
          if (y.v === 0) throw new Fail("divzero");
          x = { v: check(x.v / y.v) };
        } else x = { v: check(x.v * y.v) };
      } else if (startsPrimary()) {
        x = { v: check(x.v * unary().v) }; // 2π, 2(3), (1)(2)
      } else return x;
    }
  }

  function add(): Val {
    let x = mul();
    while (isOp("+") || isOp("-")) {
      const op = toks[p++].v;
      const y = mul();
      const amount = y.pct ? x.v * y.v : y.v; // 200+10% → 200의 10%
      x = { v: check(op === "+" ? x.v + amount : x.v - amount) };
    }
    return x;
  }

  try {
    const r = add();
    if (p < toks.length) throw new Fail("syntax");
    return { ok: true, value: Object.is(r.v, -0) ? 0 : r.v };
  } catch (e) {
    return { ok: false, error: e instanceof Fail ? e.code : "syntax" };
  }
}

/** 보여 줄 숫자: 부동소수 찌꺼기(0.1+0.2=0.30000000000000004)를 없애고 세 자리마다 쉼표. 아주 크거나 작으면 지수 표기 */
export function formatNumber(x: number, grouping = true): string {
  if (!Number.isFinite(x)) return "";
  if (x === 0) return "0";
  const a = Math.abs(x);
  if (a >= 1e15 || a < 1e-9) {
    const [m, e] = x.toExponential(10).split("e");
    return `${m.replace(/\.?0+$/, "")}E${e.replace("+", "")}`;
  }
  const rounded = Number(x.toPrecision(14));
  if (!grouping) return String(rounded);
  const [int, frac] = String(Math.abs(rounded)).split(".");
  const sign = rounded < 0 ? "-" : "";
  return sign + int.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (frac ? `.${frac}` : "");
}

/** 퍼센트 계산기 입력: 숫자(쉼표 가능)나 간단한 식. 못 읽으면 null */
export function readNumber(text: string): number | null {
  if (!text.trim()) return null;
  const r = evaluate(text);
  return r.ok ? r.value : null;
}

// ---------- 퍼센트 계산기 ----------

/** A의 B%는? */
export const percentOf = (a: number, b: number) => (a * b) / 100;

/** A의 B는 몇 %? (A가 0이면 null) */
export const whatPercent = (a: number, b: number) => (a === 0 ? null : (b / a) * 100);

/** A가 B로 변하면? 차이와 변화율(%) — A가 0이면 변화율 null */
export const change = (a: number, b: number) => ({ diff: b - a, rate: a === 0 ? null : ((b - a) / Math.abs(a)) * 100 });

/** A가 B% 늘면/줄면? 결과와 늘거나 준 양 */
export const applyPercent = (a: number, b: number, up: boolean) => {
  const amount = (a * b) / 100;
  return { result: up ? a + amount : a - amount, amount };
};

// ---------- 단추로 고치기 ----------

/** 끝에 있는 숫자의 부호 바꾸기: 12 → (−12) → 12. 끝이 숫자가 아니면 전체를 −( ) 로 */
export function toggleSign(expr: string): string {
  const wrapped = /\(−([0-9.,E]+)\)$/.exec(expr);
  if (wrapped) return expr.slice(0, wrapped.index) + wrapped[1];
  const tail = /[0-9.,]+(E-?\d+)?$/.exec(expr);
  if (tail) return `${expr.slice(0, tail.index)}(−${tail[0]})`;
  return expr ? `−(${expr})` : "−";
}
