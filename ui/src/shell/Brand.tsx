import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Character } from "../characters/Character";
import { navigate, useStore } from "../store";

/**
 * 왼쪽 위 앱 이름·로고.
 * 처음 켤 때: 로고가 뿅 나타나고 이름 글자가 하나씩 올라온다.
 * 다른 화면에서 홈으로 올 때: 로고가 한 번 콩 뛴다.
 * 움직임은 설정 '움직임'과 윈도우 '애니메이션 줄이기'를 따른다(styles.css).
 */
export function Brand() {
  const name = useStore((s) => s.boot!.app.name);
  const routeName = useStore((s) => s.route.name);
  const [hops, setHops] = useState(0);
  const prev = useRef(routeName);

  useEffect(() => {
    if (routeName === "home" && prev.current !== "home") setHops((n) => n + 1);
    prev.current = routeName;
  }, [routeName]);

  return (
    <button className="brand" onClick={() => navigate({ name: "home" })} aria-label={name} data-testid="brand">
      {/* key 가 바뀌면 다시 그려져 움직임이 처음부터 다시 돈다 */}
      <span key={hops} className={`brand-logo ${hops ? "hop" : "intro"}`}>
        <Character name="face" size={30} always />
      </span>
      <span className="brand-name" aria-hidden="true">
        {[...name].map((c, i) => (
          <span key={i} className="brand-char" style={{ "--i": i } as CSSProperties}>
            {c}
          </span>
        ))}
      </span>
    </button>
  );
}
