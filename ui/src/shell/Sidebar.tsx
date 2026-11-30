import { useEffect, useState } from "react";
import { Brand } from "./Brand";
import { t } from "../i18n";
import { navigate, useStore } from "../store";
import { Icon } from "./Icon";

export function Sidebar() {
  const boot = useStore((s) => s.boot)!;
  const route = useStore((s) => s.route);
  const currentTool =
    route.name === "tool"
      ? boot.tools.find((x) => x.id === route.id)
      : undefined;
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const favorites = useStore((s) => s.settings?.favorites) ?? [];
  const [favOpen, setFavOpen] = useState(true);
  const favTools = favorites
    .map((id) => boot.tools.find((x) => x.id === id))
    .filter((x) => x !== undefined);

  // 도구로 들어가면 그 카테고리를 펼친다
  useEffect(() => {
    if (currentTool) setOpen((o) => ({ ...o, [currentTool.category]: true }));
  }, [currentTool]);

  return (
    <nav className="sidebar">
      <Brand />

      <button
        className={`nav-item ${route.name === "home" ? "active" : ""}`}
        onClick={() => navigate({ name: "home" })}
        data-testid="nav-home"
      >
        <Icon name="home" />
        <span>{t("nav.home")}</span>
      </button>

      <div className="nav-label">{t("nav.categories")}</div>
      <div className="nav-scroll">
        {/* 즐겨찾기: 별 누른 도구를 맨 위에 따로 모아 보여 준다(카테고리 안의 별 표시는 그대로) */}
        {favTools.length > 0 && (
          <div className="nav-group nav-favorites" data-testid="nav-favorites">
            <button
              className={`nav-item ${currentTool && favorites.includes(currentTool.id) ? "within" : ""}`}
              aria-expanded={favOpen}
              onClick={() => setFavOpen(!favOpen)}
              data-testid="nav-cat-favorites"
            >
              <Icon name="star" filled />
              <span>{t("nav.favorites")}</span>
              <Icon name="chevron" size={16} className={`chev ${favOpen ? "open" : ""}`} />
            </button>
            {favOpen && (
              <div className="nav-tools">
                {favTools.map((tool) => (
                  <button
                    key={tool.id}
                    className={`nav-tool ${currentTool?.id === tool.id ? "active" : ""}`}
                    onClick={() => navigate({ name: "tool", id: tool.id })}
                    data-testid={`nav-fav-${tool.id}`}
                  >
                    <span className="nav-tool-name">{tool.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {boot.categories.map((cat) => {
          const tools = boot.tools.filter((x) => x.category === cat.id);
          const expanded = !!open[cat.id];
          return (
            <div key={cat.id} className="nav-group">
              <button
                className={`nav-item ${currentTool?.category === cat.id ? "within" : ""}`}
                aria-expanded={expanded}
                onClick={() => setOpen((o) => ({ ...o, [cat.id]: !expanded }))}
                data-testid={`nav-cat-${cat.id}`}
              >
                <Icon name={cat.icon} />
                <span>{cat.name}</span>
                <Icon
                  name="chevron"
                  size={16}
                  className={`chev ${expanded ? "open" : ""}`}
                />
              </button>
              {expanded && (
                <div className="nav-tools">
                  {tools.length === 0 && (
                    <div className="nav-empty">{t("nav.empty")}</div>
                  )}
                  {tools.map((tool) => (
                    <button
                      key={tool.id}
                      className={`nav-tool ${currentTool?.id === tool.id ? "active" : ""}`}
                      onClick={() => navigate({ name: "tool", id: tool.id })}
                      data-testid={`nav-tool-${tool.id}`}
                    >
                      <span className="nav-tool-name">{tool.name}</span>
                      {favorites.includes(tool.id) && (
                        <span
                          className="nav-star"
                          title={t("nav.favorite")}
                          aria-label={t("nav.favorite")}
                          data-testid={`nav-star-${tool.id}`}
                        >
                          <Icon name="star" filled size={13} />
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <button
        className={`nav-item nav-guide ${route.name === "guide" ? "active" : ""}`}
        onClick={() => navigate({ name: "guide" })}
        data-testid="nav-guide"
      >
        <Icon name="book" />
        <span>{t("nav.guide")}</span>
      </button>

      <button
        className={`nav-item nav-settings ${route.name === "settings" ? "active" : ""}`}
        onClick={() => navigate({ name: "settings" })}
        data-testid="nav-settings"
      >
        <Icon name="settings" />
        <span>{t("nav.settings")}</span>
      </button>
    </nav>
  );
}
