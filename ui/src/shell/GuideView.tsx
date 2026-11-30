// 사용 설명서 화면. 글과 그림은 모두 guide/guide.md + guide/img 에서 온다(백엔드 api.guide 가 나눠 줌).
// 이 파일에는 글을 넣지 않는다: 사용자가 Markdown 파일만 고치면 바뀐다.
import { useEffect, useRef, useState } from "react";
import { getApi } from "../bridge";
import { t } from "../i18n";
import { navigate, useStore } from "../store";
import type { Guide, GuideBlock, GuideItem, GuideSpan } from "../types";
import { Icon } from "./Icon";
import "./guide.css";

// 그림은 한 번 읽으면 앱이 켜져 있는 동안 기억(설명서를 다시 열 때 빠르게)
const imageCache = new Map<string, string | null>();

function Spans({ spans }: { spans: GuideSpan[] }) {
  return (
    <>
      {spans.map((s, i) =>
        s.k ? <kbd key={i}>{s.t}</kbd> : s.b ? <strong key={i}>{s.t}</strong> : <span key={i}>{s.t}</span>,
      )}
    </>
  );
}

function Blocks({ blocks }: { blocks: GuideBlock[] }) {
  return (
    <>
      {blocks.map((b, i) => {
        if (b.type === "p") return <p key={i}><Spans spans={b.spans} /></p>;
        if (b.type === "tip")
          return (
            <p key={i} className="guide-tip" data-testid="guide-tip">
              {b.label && <strong className="guide-tip-label">{b.label}</strong>}
              <Spans spans={b.spans} />
            </p>
          );
        const List = b.type === "steps" ? "ol" : "ul";
        return (
          <List key={i} className={b.type === "steps" ? "guide-steps" : "guide-list"}>
            {b.items.map((it, j) => <li key={j}><Spans spans={it} /></li>)}
          </List>
        );
      })}
    </>
  );
}

/** 화면에 가까워지면 그림을 읽는다(그림 22장을 한꺼번에 읽지 않게) */
function GuideImage({ name, alt, onOpen }: { name: string; alt: string; onOpen: (src: string) => void }) {
  const [src, setSrc] = useState<string | null | undefined>(imageCache.get(name));
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (src !== undefined || !ref.current) return;
    let alive = true;
    const io = new IntersectionObserver(
      (entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        io.disconnect();
        void getApi()
          .then((api) => api.guide_image(name))
          .then((data) => {
            imageCache.set(name, data);
            if (alive) setSrc(data);
          });
      },
      { rootMargin: "600px 0px" },
    );
    io.observe(ref.current);
    return () => {
      alive = false;
      io.disconnect();
    };
  }, [name, src]);
  return (
    <button
      ref={ref}
      className="guide-shot"
      onClick={() => src && onOpen(src)}
      disabled={!src}
      aria-label={t("guide.zoom", { name: alt })}
      title={t("guide.zoomHint")}
      data-testid="guide-shot"
    >
      {src ? <img src={src} alt={alt} /> : <span className="guide-shot-empty">{src === null ? name : ""}</span>}
    </button>
  );
}

function Item({ item, onOpen }: { item: GuideItem; onOpen: (src: string) => void }) {
  const tool = useStore((s) => (item.tool ? s.boot?.tools.find((x) => x.id === item.tool) : undefined));
  const [main, sub] = item.title.split(" — ");
  return (
    <article className="guide-item" data-testid="guide-item">
      {item.images.length > 0 && (
        <figure className="guide-figure">
          {item.images.map((img) => <GuideImage key={img} name={img} alt={main} onOpen={onOpen} />)}
          {item.caption && <figcaption className="muted">{item.caption}</figcaption>}
        </figure>
      )}
      <div className="guide-text">
        <h3>
          {main}
          {sub && <span className="guide-sub"> — {sub}</span>}
        </h3>
        <Blocks blocks={item.blocks} />
        {tool && (
          <button
            className="btn small guide-open"
            onClick={() => navigate({ name: "tool", id: tool.id })}
            data-testid={`guide-open-${tool.id}`}
          >
            {t("guide.openTool", { name: tool.name })}
            <Icon name="arrowRight" size={16} />
          </button>
        )}
      </div>
    </article>
  );
}

export function GuideView() {
  const [guide, setGuide] = useState<Guide | null | undefined>(undefined);
  const [zoom, setZoom] = useState<string | null>(null);

  // 열 때마다 파일에서 새로 읽는다(글을 고친 뒤 다시 열면 바로 보이게)
  useEffect(() => {
    let alive = true;
    void getApi()
      .then((api) => api.guide())
      .then((g) => alive && setGuide(g))
      .catch(() => alive && setGuide(null));
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!zoom) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setZoom(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoom]);

  if (guide === undefined) return <div className="page guide" data-testid="guide"><p className="muted">{t("app.loading")}</p></div>;
  if (guide === null)
    return (
      <div className="page guide" data-testid="guide">
        <p className="muted">{t("guide.missing")}</p>
      </div>
    );

  const jump = (id: string) => document.getElementById(`guide-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <div className="page guide" data-testid="guide">
      {guide.problems.length > 0 && (
        <div className="guide-problems" role="status" data-testid="guide-problems">
          <strong>{t("guide.problems")}</strong>
          <ul>
            {guide.problems.map((p, i) => (
              <li key={i}>{t(p.code === "image_missing" ? "guide.problem.image" : "guide.problem.tool", { name: p.name, line: p.line })}</li>
            ))}
          </ul>
        </div>
      )}

      <header className="guide-head">
        <div className="guide-title-row">
          <h1>{guide.title}</h1>
          <button
            className="btn small"
            onClick={() => void getApi().then((api) => api.guide_document())}
            title={t("guide.documentHint")}
            data-testid="guide-document"
          >
            <Icon name="file" size={16} />
            {t("guide.document")}
          </button>
        </div>
        <Blocks blocks={guide.intro} />
      </header>

      {guide.sections.length > 1 && (
        <nav className="guide-toc" aria-label={t("guide.toc")} data-testid="guide-toc">
          {guide.sections.filter((s) => s.name).map((s) => (
            <button key={s.id} className="chip button" onClick={() => jump(s.id)}>
              {s.name}
            </button>
          ))}
        </nav>
      )}

      {guide.sections.map((section) => (
        <section key={section.id} id={`guide-${section.id}`} className="guide-section" data-testid="guide-section">
          {(section.name || section.subtitle) && (
            <header className="guide-section-head">
              {section.name && <span className="guide-tag">{section.name}</span>}
              {section.subtitle && <h2>{section.subtitle}</h2>}
              <Blocks blocks={section.blocks} />
            </header>
          )}
          {section.items.map((item, i) => <Item key={i} item={item} onOpen={setZoom} />)}
        </section>
      ))}

      {guide.footer.length > 0 && (
        <footer className="guide-footer muted">
          <Blocks blocks={guide.footer} />
        </footer>
      )}

      {zoom && (
        <div className="guide-zoom" onClick={() => setZoom(null)} role="dialog" aria-modal="true" data-testid="guide-zoom">
          <img src={zoom} alt="" />
          <button className="icon-btn guide-zoom-close" aria-label={t("common.close")} onClick={() => setZoom(null)}>
            <Icon name="close" size={20} />
          </button>
        </div>
      )}
    </div>
  );
}
