import { t } from "../i18n";
import { navigate, toggleFavorite, useStore } from "../store";
import type { Manifest } from "../types";
import { Icon } from "./Icon";

export function ToolCard({ tool, onOpen }: { tool: Manifest; onOpen?: () => void }) {
  const category = useStore((s) => s.boot?.categories.find((c) => c.id === tool.category));
  const favorites = useStore((s) => s.settings?.favorites);
  const fav = favorites?.includes(tool.id) ?? false;
  return (
    <div className="tool-card">
      <button
        className="tool-card-main"
        onClick={() => (onOpen ? onOpen() : navigate({ name: "tool", id: tool.id }))}
        data-testid={`card-${tool.id}`}
      >
        <span className="tool-card-icon">
          <Icon name={category?.icon ?? "etc"} />
        </span>
        <span className="tool-card-text">
          <span className="tool-card-name">{tool.name}</span>
          <span className="tool-card-desc">{tool.description || category?.name}</span>
        </span>
      </button>
      <button
        className={`star ${fav ? "on" : ""}`}
        onClick={() => void toggleFavorite(tool.id)}
        title={fav ? t("tool.unfavorite") : t("tool.favorite")}
        aria-label={fav ? t("tool.unfavorite") : t("tool.favorite")}
        aria-pressed={fav}
      >
        <Icon name="star" filled={fav} size={18} />
      </button>
    </div>
  );
}
