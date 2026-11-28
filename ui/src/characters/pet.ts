// 캐릭터 누르기(쓰다듬기) 반응 고르기와 눈 깜빡임 그림 만들기. 화면 그리기와 떼어 둔 순수 함수들.
import type { MessageKey } from "../i18n";

export type PetMove = "boing" | "tickle" | "dizzy" | "hop";

export interface PetReaction {
  move: PetMove;
  /** 말풍선 문구 키(없으면 말풍선 없음) */
  say: MessageKey | null;
  params?: Record<string, number>;
  hearts: number;
  stars: number;
  /** happy: 잠깐 웃는 얼굴, dizzy: 잠깐 어지러운 얼굴 */
  mood: "happy" | "dizzy";
}

/** 이 시간 안에 다시 누르면 연속으로 친다 */
export const COMBO_GAP_MS = 1200;

const MILESTONES = new Set([10, 30, 50, 100, 200, 300, 500, 777, 1000]);
const GIGGLES: MessageKey[] = ["character.say.giggle1", "character.say.giggle2", "character.say.giggle3"];
const SPECIALS: MessageKey[] = ["character.say.special1", "character.say.special2", "character.say.special3"];
/** 한 번 누를 때 가끔(이 확률로) 나오는 특별한 말 */
const SPECIAL_CHANCE = 0.04;

export function isMilestone(total: number): boolean {
  return MILESTONES.has(total) || (total > 1000 && total % 1000 === 0);
}

/** total: 지금까지 누른 횟수(이번 포함), combo: 연속으로 누른 횟수, roll: 0~1 난수 */
export function petReaction(total: number, combo: number, roll: number): PetReaction {
  if (isMilestone(total)) return { move: "hop", say: "character.say.milestone", params: { count: total }, hearts: 2, stars: 3, mood: "happy" };
  if (combo >= 10) return { move: "dizzy", say: "character.say.dizzy", hearts: 0, stars: 0, mood: "dizzy" };
  if (combo >= 6) return { move: "tickle", say: "character.say.tickle", hearts: 2, stars: 0, mood: "happy" };
  if (combo >= 3) return { move: "boing", say: GIGGLES[Math.min(2, Math.floor(roll * 3))], hearts: 1, stars: 0, mood: "happy" };
  if (combo === 1 && roll < SPECIAL_CHANCE) {
    return { move: "hop", say: SPECIALS[Math.min(2, Math.floor((roll / SPECIAL_CHANCE) * 3))], hearts: 1, stars: 2, mood: "happy" };
  }
  return { move: "boing", say: null, hearts: 1, stars: 0, mood: "happy" };
}

/** 움직임 하나(Web Animations). 색은 없고 모양만 바꾼다. */
export const MOVES: Record<PetMove, { frames: Keyframe[]; ms: number; easing: string }> = {
  boing: {
    frames: [{ transform: "scale(1.1, 0.86)" }, { transform: "scale(0.94, 1.08)" }, { transform: "scale(1.03, 0.97)" }, { transform: "none" }],
    ms: 420,
    easing: "ease-out",
  },
  tickle: {
    frames: [{ transform: "none" }, { transform: "rotate(-9deg)" }, { transform: "rotate(8deg)" }, { transform: "rotate(-6deg)" }, { transform: "rotate(4deg)" }, { transform: "none" }],
    ms: 520,
    easing: "ease-in-out",
  },
  dizzy: {
    frames: [{ transform: "none" }, { transform: "rotate(200deg) scale(0.95)" }, { transform: "rotate(360deg)" }],
    ms: 700,
    easing: "cubic-bezier(0.3, 0, 0.3, 1)",
  },
  hop: {
    frames: [{ transform: "none" }, { transform: "scale(1.08, 0.9)", offset: 0.15 }, { transform: "translateY(-16px) scale(0.96, 1.06)", offset: 0.5 }, { transform: "scale(1.06, 0.92)", offset: 0.82 }, { transform: "none" }],
    ms: 650,
    easing: "ease-out",
  },
};

// ---------- 눈 깜빡임 ----------
// 그림(SVG) 안에 class="eye" 인 눈이 있으면, 눈을 납작하게 한 그림을 하나 더 만들어
// 아주 잠깐만 바꿔 보여 준다(계속 움직이는 애니메이션이 아니라 CPU를 거의 안 쓴다).
// 외주 그림에 eye 표시가 없거나 PNG면 깜빡이지 않는다.

const SVG_PREFIX = "data:image/svg+xml;base64,";
const EYE = /class\s*=\s*["'][^"']*\beye\b/;
const LID = "<style>.eye{transform-box:fill-box;transform-origin:center;transform:scaleY(0.12)}</style>";
const blinkCache = new Map<string, string | null>();

export function blinkVariant(src: string): string | null {
  const cached = blinkCache.get(src);
  if (cached !== undefined) return cached;
  let result: string | null = null;
  if (src.startsWith(SVG_PREFIX)) {
    try {
      const bytes = Uint8Array.from(atob(src.slice(SVG_PREFIX.length)), (c) => c.charCodeAt(0));
      const text = new TextDecoder().decode(bytes);
      const end = text.lastIndexOf("</svg>");
      if (end > 0 && EYE.test(text)) {
        const out = new TextEncoder().encode(text.slice(0, end) + LID + text.slice(end));
        let binary = "";
        for (const b of out) binary += String.fromCharCode(b);
        result = SVG_PREFIX + btoa(binary);
      }
    } catch {
      result = null;
    }
  }
  blinkCache.set(src, result);
  return result;
}
