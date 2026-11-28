// 화면 넘침 검사: 글꼴을 바꿔도 줄이 패널 밖으로 나가거나, 이름표가 한 글자씩 세로로 접히면 안 된다.
// 결과: { hscroll: 가로 스크롤이 생긴 스크롤 영역, outside: 패널 밖으로 나간 요소, squeezed: 한 글자 폭으로 눌린 글자 }
(() => {
  const main = document.querySelector(".main") || document.body;
  const visible = (el) => {
    const s = getComputedStyle(el);
    if (s.visibility === "hidden" || s.display === "none") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const name = (el) => {
    const id = el.dataset.testid ? `[data-testid=${el.dataset.testid}]` : "";
    const cls = typeof el.className === "string" && el.className ? "." + el.className.trim().split(/\s+/).join(".") : "";
    return `${el.tagName.toLowerCase()}${id}${cls} "${(el.textContent || "").trim().slice(0, 30)}"`;
  };
  const clips = (el) => {
    const s = getComputedStyle(el);
    return s.overflowX !== "visible" || s.overflow !== "visible";
  };
  const hscroll = [];
  for (const el of [main, ...main.querySelectorAll("*")]) {
    const s = getComputedStyle(el);
    if (!visible(el) || !(s.overflowX === "auto" || s.overflowX === "scroll")) continue;
    // 일부러 가로로 미는 영역(표·타임라인 등)은 data-hscroll 로 표시
    if (el.closest("[data-hscroll]")) continue;
    if (el.scrollWidth > el.clientWidth + 1) hscroll.push(name(el));
  }
  const outside = [];
  const squeezed = [];
  for (const el of main.querySelectorAll("*")) {
    if (!visible(el) || el.closest("[data-hscroll]")) continue;
    const r = el.getBoundingClientRect();
    // 가장 가까운 패널(또는 잘라 내는 조상) 안에 있어야 한다
    let box = null;
    for (let p = el; p && p !== main; p = p.parentElement) {
      if (getComputedStyle(p).position === "fixed") break; // 대화 상자·떠 있는 단추는 화면 기준
      if (p === el) continue;
      if (clips(p)) break;
      if (p.classList.contains("panel") || p.classList.contains("page")) {
        box = p;
        break;
      }
    }
    if (box) {
      const b = box.getBoundingClientRect();
      if (r.right > b.right + 1 || r.left < b.left - 1) outside.push(name(el));
    }
    // 글자가 들어 있는데 폭이 글자 1~2개뿐이고 여러 줄로 접힌 것
    const own = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join("");
    if (own.length >= 3) {
      const fs = parseFloat(getComputedStyle(el).fontSize) || 14;
      if (r.width < fs * 2.2 && r.height > fs * 2.6) squeezed.push(name(el));
    }
  }
  return JSON.stringify({ hscroll, outside: outside.slice(0, 20), squeezed: squeezed.slice(0, 20) });
})();
