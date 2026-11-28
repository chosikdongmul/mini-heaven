// 캐릭터 그림. 그림 파일은 백엔드가 assets/character/<이름>.svg|png 에서 읽어 준다.
// 외주 그림을 같은 이름으로 넣으면 코드 수정 없이 바뀐다.
// 상태마다 작은 움직임(styles.css 의 '캐릭터'), 눈 깜빡임, pet 이면 눌러서 쓰다듬기(클리커).
import { type CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { t, tDynamic } from "../i18n";
import { Icon } from "../shell/Icon";
import { updateSettings, useStore } from "../store";
import type { CharacterName } from "../types";
import { blinkVariant, COMBO_GAP_MS, MOVES, petReaction } from "./pet";

interface Props {
  name: CharacterName;
  size?: number;
  className?: string;
  /** 설정에서 캐릭터를 숨겨도 보여야 하는 곳(로고)에만 true */
  always?: boolean;
  /** 눌러서 쓰다듬을 수 있게(작업을 방해하지 않는 곳에만). 말풍선이 나올 쪽 */
  pet?: "left" | "right";
}

export function Character({ name, size = 96, className = "", always = false, pet }: Props) {
  const visible = useStore((s) => s.settings?.character ?? true);
  if (!visible && !always) return null;
  if (pet) return <PetCharacter name={name} size={size} className={className} side={pet} />;
  return <CharacterImage name={name} size={size} className={className} alt={always ? t("character.alt") : ""} />;
}

/** 움직여도 되는지: 앱 설정 '움직임' + 윈도우의 '애니메이션 줄이기' */
function useLively(): boolean {
  const motion = useStore((s) => s.settings?.motion ?? true);
  const query = useMemo(() => window.matchMedia?.("(prefers-reduced-motion: reduce)") ?? null, []);
  const [reduced, setReduced] = useState(() => query?.matches ?? false);
  useEffect(() => {
    if (!query) return;
    const onChange = () => setReduced(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, [query]);
  return motion && !reduced;
}

/** 몇 초마다 한 번(가끔 두 번) 잠깐 true. 창이 안 보이면 쉰다. */
function useBlink(enabled: boolean): boolean {
  const [shut, setShut] = useState(false);
  useEffect(() => {
    if (!enabled) return;
    let timer = 0;
    const later = (ms: number, fn: () => void) => {
      timer = window.setTimeout(fn, ms);
    };
    const blink = (again: boolean) => {
      setShut(true);
      later(130, () => {
        setShut(false);
        if (again) later(160, () => blink(false));
        else wait();
      });
    };
    const wait = () => later(2600 + Math.random() * 4200, () => (document.hidden ? wait() : blink(Math.random() < 0.2)));
    wait();
    return () => {
      window.clearTimeout(timer);
      setShut(false);
    };
  }, [enabled]);
  return shut;
}

function CharacterImage({ name, size, className = "", alt = "" }: { name: CharacterName; size: number; className?: string; alt?: string }) {
  const image = useStore((s) => s.boot?.characters[name] ?? null);
  const lively = useLively();
  const blinkSrc = useMemo(() => (image && lively ? blinkVariant(image.src) : null), [image?.src, lively]);
  const shut = useBlink(!!blinkSrc);
  if (!image) return null;
  return (
    <span className={`character character-${name} ${shut ? "blinking" : ""} ${className}`} style={{ width: size, height: size }}>
      <img
        className="character-img"
        src={image.src}
        srcSet={image.src2x ? `${image.src} 1x, ${image.src2x} 2x` : undefined}
        width={size}
        height={size}
        alt={alt}
        draggable={false}
      />
      {blinkSrc && <img className="character-blink" src={blinkSrc} width={size} height={size} alt="" aria-hidden="true" draggable={false} />}
    </span>
  );
}

// ---------- 쓰다듬기(클리커) ----------

// 누른 횟수: 화면에서 바로 세고, 저장은 잠깐 모았다가 한 번에(빨리 여러 번 눌러도 파일을 한 번만 씀)
let petTotal = 0;
let saveTimer = 0;
function countPet(saved: number): number {
  petTotal = Math.max(petTotal, saved) + 1;
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => void updateSettings({ pet_count: petTotal }), 700);
  return petTotal;
}

interface Burst {
  id: number;
  icon: "heart" | "star";
  dx: number;
  rot: number;
  delay: number;
}

let seq = 1;

function PetCharacter({ name, size, className, side }: { name: CharacterName; size: number; className: string; side: "left" | "right" }) {
  const saved = useStore((s) => s.settings?.pet_count ?? 0);
  const lively = useLively();
  const body = useRef<HTMLSpanElement>(null);
  const combo = useRef({ n: 0, at: 0 });
  const timers = useRef<{ face?: number; bubble?: number }>({});
  const [face, setFace] = useState<CharacterName | null>(null);
  const [bubble, setBubble] = useState<{ id: number; text: string } | null>(null);
  const [bursts, setBursts] = useState<Burst[]>([]);
  const [count, setCount] = useState(0);

  useEffect(
    () => () => {
      window.clearTimeout(timers.current.face);
      window.clearTimeout(timers.current.bubble);
    },
    [],
  );

  const poke = () => {
    const now = performance.now();
    const n = now - combo.current.at < COMBO_GAP_MS ? combo.current.n + 1 : 1;
    combo.current = { n, at: now };
    const total = countPet(saved);
    setCount(total);
    const r = petReaction(total, n, Math.random());

    // 얼굴: 잠깐 웃거나(완료 얼굴) 어지러워하다가 원래대로. 시무룩할 땐 기운을 차린 얼굴
    const happy: CharacterName = name === "fail" ? "idle" : "done";
    setFace(r.mood === "dizzy" ? "fail" : happy);
    window.clearTimeout(timers.current.face);
    timers.current.face = window.setTimeout(() => setFace(null), r.mood === "dizzy" ? 1500 : 900);

    const say = name === "fail" && n < 3 && !r.params ? "character.say.cheer" : r.say;
    if (say) {
      setBubble({ id: seq++, text: tDynamic(say, r.params) });
      window.clearTimeout(timers.current.bubble);
      timers.current.bubble = window.setTimeout(() => setBubble(null), 1700);
    }

    if (!lively) return;
    const move = MOVES[r.move];
    body.current?.getAnimations().forEach((a) => a.cancel());
    body.current?.animate(move.frames, { duration: move.ms, easing: move.easing });
    const fresh: Burst[] = [];
    for (let i = 0; i < r.hearts + r.stars; i++) {
      fresh.push({ id: seq++, icon: i < r.hearts ? "heart" : "star", dx: Math.round((Math.random() - 0.5) * 44), rot: Math.round((Math.random() - 0.5) * 50), delay: i * 70 });
    }
    if (fresh.length) {
      setBursts((b) => [...b.slice(-8), ...fresh]);
      const ids = new Set(fresh.map((f) => f.id));
      window.setTimeout(() => setBursts((b) => b.filter((x) => !ids.has(x.id))), 1300);
    }
  };

  return (
    <button
      type="button"
      className={`character-pet pet-${side} ${className}`}
      onClick={poke}
      aria-label={t("character.pet")}
      data-testid={`pet-${name}`}
      data-pets={count || saved}
    >
      <span className="pet-body" ref={body}>
        <CharacterImage name={face ?? name} size={size} />
      </span>
      {bubble && (
        <span key={bubble.id} className="pet-bubble" aria-hidden="true" data-testid="pet-bubble">
          {bubble.text}
        </span>
      )}
      {bursts.map((b) => (
        <span
          key={b.id}
          className={`pet-burst pet-burst-${b.icon}`}
          aria-hidden="true"
          style={{ "--dx": `${b.dx}px`, "--rot": `${b.rot}deg`, animationDelay: `${b.delay}ms` } as CSSProperties}
        >
          <Icon name={b.icon} size={b.icon === "heart" ? 16 : 13} filled />
        </span>
      ))}
    </button>
  );
}
