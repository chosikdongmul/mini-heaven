// 계산기 엔진 확인(node 24 로 바로 실행: node tests/js/calc_check.ts). 실패하면 종료 코드 1.
import {
  applyPercent, change, evaluate, formatNumber, percentOf, readNumber, toggleSign, whatPercent,
} from "../../ui/src/tools/calculator/calc.ts";

const fails: string[] = [];
const near = (a: number, b: number) => Math.abs(a - b) < 1e-9 * Math.max(1, Math.abs(b));
function val(expr: string, want: number, angle: "deg" | "rad" = "deg", ans = 0) {
  const r = evaluate(expr, angle, ans);
  if (!r.ok || !near(r.value, want)) fails.push(`${expr} → ${JSON.stringify(r)} (기대 ${want})`);
}
function err(expr: string, want: string) {
  const r = evaluate(expr);
  if (r.ok || r.error !== want) fails.push(`${expr} → ${JSON.stringify(r)} (기대 오류 ${want})`);
}
function eq(label: string, got: unknown, want: unknown) {
  if (JSON.stringify(got) !== JSON.stringify(want)) fails.push(`${label}: ${JSON.stringify(got)} (기대 ${JSON.stringify(want)})`);
}

val("1+2×3", 7);
val("(1+2)*3", 9);
val("10÷4", 2.5);
val("7−10", -3);
val("2^3^2", 512);
val("-2^2", -4);
val("2^-1", 0.5);
val("200+10%", 220);
val("200-10%", 180);
val("200×10%", 20);
val("50%", 0.5);
val("sin(30)", 0.5);
val("cos(60)", 0.5);
val("sin(180)", 0);
val("asin(1)", 90);
val("sin(pi/2)", 1, "rad");
val("ln(e)", 1);
val("log(1000)", 3);
val("√9+1", 4);
val("√(16)", 4);
val("cbrt(27)", 3);
val("5!", 120);
val("3²+4²", 25);
val("2³", 8);
val("1.5E3", 1500);
val("2E-2", 0.02);
val("2π", 2 * Math.PI);
val("2(3+1)", 8);
val("(1+2)(3+4)", 21);
val("(1+2", 3);
val("((2+3)*4", 20);
val("1,234+1", 1235);
val("Ans×2", 84, "deg", 42);
val("abs(-5)", 5);
val("10^3", 1000);
val("e^2", Math.E ** 2);
err("1/0", "divzero");
err("tan(90)", "domain");
err("√(-1)", "domain");
err("ln(0)", "domain");
err("(-1)!", "domain");
err("1+", "incomplete");
err("", "incomplete");
err("2**3", "incomplete");
err("1+abc", "syntax");
err("200!", "overflow");
err("()", "syntax");

const r = evaluate("0.1+0.2");
eq("0.1+0.2 표시", r.ok && formatNumber(r.value), "0.3");
eq("쉼표", formatNumber(1234567.5), "1,234,567.5");
eq("음수 쉼표", formatNumber(-1234), "-1,234");
eq("아주 큼", formatNumber(1.5e20), "1.5E20");
eq("아주 작음", formatNumber(2.5e-12), "2.5E-12");
eq("쉼표 없이", formatNumber(1234.5, false), "1234.5");
eq("1/3", formatNumber(1 / 3), "0.33333333333333");

eq("readNumber 쉼표", readNumber("12,000"), 12000);
eq("readNumber 식", readNumber("3*1,000"), 3000);
eq("readNumber 빈칸", readNumber(" "), null);
eq("readNumber 오류", readNumber("1+"), null);

eq("A의 B%", percentOf(50000, 15), 7500);
eq("A의 B는 몇 %", whatPercent(200, 50), 25);
eq("0의 B는 몇 %", whatPercent(0, 5), null);
eq("변하면 증가", change(100, 125), { diff: 25, rate: 25 });
eq("변하면 감소", change(200, 150), { diff: -50, rate: -25 });
eq("0에서 변하면", change(0, 5), { diff: 5, rate: null });
eq("증가하면", applyPercent(10000, 10, true), { result: 11000, amount: 1000 });
eq("감소하면", applyPercent(10000, 30, false), { result: 7000, amount: 3000 });

eq("부호 바꾸기", toggleSign("3+12"), "3+(−12)");
eq("부호 되돌리기", toggleSign("3+(−12)"), "3+12");
eq("부호 식 전체", toggleSign("(1+2)"), "−((1+2))");
val("3+(−12)", -9);

if (fails.length) {
  console.log(fails.join("\n"));
  process.exit(1);
}
console.log(`ok ${"계산기 엔진"}`);
