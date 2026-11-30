import { useMemo, useState } from "react";
import { Character } from "../characters/Character";
import { t } from "../i18n";
import { formatSize, normalize } from "../lib/format";
import { navigate, passTo, setState, useStore } from "../store";
import type { Manifest } from "../types";
import { Icon } from "./Icon";
import { ToolCard } from "./ToolCard";

function search(tools: Manifest[], query: string): Manifest[] {
  const q = normalize(query);
  if (!q) return [];
  return tools.filter((tool) =>
    [tool.name, tool.description, ...tool.keywords].some((text) => normalize(text).includes(q)),
  );
}

export function Home() {
  const boot = useStore((s) => s.boot)!;
  const settings = useStore((s) => s.settings)!;
  const drop = useStore((s) => s.homeDrop);
  const [query, setQuery] = useState("");

  const byId = (id: string) => boot.tools.find((x) => x.id === id);
  const results = useMemo(() => search(boot.tools, query), [boot.tools, query]);
  const favorites = settings.favorites.map(byId).filter(Boolean) as Manifest[];
  const recents = settings.recents.map(byId).filter(Boolean) as Manifest[];
  const starter = boot.tools.filter((x) => x.tier > 0).slice(0, 6);
  const starterOrAll = starter.length ? starter : boot.tools.slice(0, 6);

  return (
    <div className="page home">
      <header className="home-head">
        <div className="home-search">
          <h1>{t("home.greeting")}</h1>
          <label className="search">
            <Icon name="search" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("home.searchPlaceholder")}
              autoFocus
              data-testid="search"
            />
          </label>
        </div>
        <Character name="hello" size={88} className="corner-character" pet="left" />
      </header>

      {query && (
        <section>
          <h2>{t("home.searchResults")}</h2>
          {results.length ? (
            <div className="card-grid">{results.map((tool) => <ToolCard key={tool.id} tool={tool} />)}</div>
          ) : (
            <p className="muted">{t("home.searchEmpty", { query })}</p>
          )}
        </section>
      )}

      {drop && (
        <section className="drop-result" data-testid="drop-result">
          <div className="section-head">
            <h2>{t("home.dropTitle")}</h2>
            <button className="icon-btn" onClick={() => setState({ homeDrop: null })} aria-label={t("common.close")}>
              <Icon name="close" size={18} />
            </button>
          </div>
          <div className="chips">
            {drop.files.slice(0, 6).map((f) => (
              <span className="chip" key={f.path} title={f.path}>
                <Icon name="file" size={16} />
                {f.name}
                {f.size !== null && <span className="muted"> · {formatSize(f.size)}</span>}
              </span>
            ))}
            {drop.files.length > 6 && <span className="chip">{t("home.dropFiles", { count: drop.files.length })}</span>}
          </div>
          {drop.tools.length ? (
            <div className="card-grid">
              {drop.tools.map(byId).filter(Boolean).map((tool) => (
                <ToolCard
                  key={tool!.id}
                  tool={tool!}
                  onOpen={() => {
                    setState({ homeDrop: null });
                    void passTo(tool!.id, drop.files.map((f) => f.path));
                  }}
                />
              ))}
            </div>
          ) : (
            <p className="muted">{t("home.dropNone")}</p>
          )}
        </section>
      )}

      <section>
        <h2>{t("home.favorites")}</h2>
        {favorites.length ? (
          <div className="card-grid">{favorites.map((tool) => <ToolCard key={tool.id} tool={tool} />)}</div>
        ) : (
          <p className="muted">{t("home.favoritesEmpty")}</p>
        )}
      </section>

      {recents.length > 0 && (
        <section>
          <h2>{t("home.recents")}</h2>
          <div className="card-grid">{recents.map((tool) => <ToolCard key={tool.id} tool={tool} />)}</div>
        </section>
      )}

      {recents.length === 0 && favorites.length === 0 && (
        <section>
          <h2>{t("home.allTools")}</h2>
          <div className="card-grid">{starterOrAll.map((tool) => <ToolCard key={tool.id} tool={tool} />)}</div>
        </section>
      )}

      <p className="hint">
        <Icon name="download" size={18} />
        {t("home.dropHint")}
      </p>
      <p className="hint">
        <Icon name="book" size={18} />
        <button className="link-btn" onClick={() => navigate({ name: "guide" })} data-testid="home-guide">
          {t("home.guide")}
        </button>
      </p>
      <p className="home-maker muted" data-testid="home-maker">
        {boot.app.maker.mark && <img src={boot.app.maker.mark} alt="" />}
        {t("about.madeBy", { name: boot.app.maker.name })}
      </p>
    </div>
  );
}
