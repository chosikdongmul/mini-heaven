// 넣은 파일 목록. 순서가 중요한 도구(이어붙이기 등, batch "all")는 끌거나 화살표로 순서를 바꾼다.
import { useState } from "react";
import { t } from "../i18n";
import { formatSize } from "../lib/format";
import { moveInput, removeInput } from "../store";
import type { FileInfo } from "../types";
import { Icon } from "./Icon";

const DRAG_TYPE = "application/x-mh-index";

interface Props {
  toolId: string;
  files: FileInfo[];
  ordered: boolean;
  disabled: boolean;
}

export function FileList({ toolId, files, ordered, disabled }: Props) {
  const [dragging, setDragging] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const canOrder = ordered && files.length > 1 && !disabled;

  return (
    <>
      <ul className={`file-list ${canOrder ? "ordered" : ""}`} data-testid="file-list">
        {files.map((f, i) => (
          <li
            key={f.path}
            draggable={canOrder}
            className={`${dragging === i ? "dragging" : ""} ${over === i && dragging !== i ? "drop-target" : ""}`}
            onDragStart={(e) => {
              e.dataTransfer.setData(DRAG_TYPE, String(i));
              e.dataTransfer.effectAllowed = "move";
              setDragging(i);
            }}
            onDragOver={(e) => {
              if (dragging === null) return;
              e.preventDefault();
              setOver(i);
            }}
            onDrop={(e) => {
              if (dragging === null) return;
              e.preventDefault();
              e.stopPropagation();
              moveInput(toolId, dragging, i);
              setDragging(null);
              setOver(null);
            }}
            onDragEnd={() => {
              setDragging(null);
              setOver(null);
            }}
          >
            {canOrder ? <span className="order-no">{i + 1}</span> : <Icon name="file" size={18} />}
            <span className="file-name" title={f.path}>{f.name}</span>
            <span className="muted">{formatSize(f.size)}</span>
            {canOrder && (
              <>
                <button
                  className="icon-btn"
                  onClick={() => moveInput(toolId, i, i - 1)}
                  disabled={i === 0}
                  aria-label={t("tool.moveUp")}
                  title={t("tool.moveUp")}
                >
                  <Icon name="chevron" size={16} className="rot-up" />
                </button>
                <button
                  className="icon-btn"
                  onClick={() => moveInput(toolId, i, i + 1)}
                  disabled={i === files.length - 1}
                  aria-label={t("tool.moveDown")}
                  title={t("tool.moveDown")}
                >
                  <Icon name="chevron" size={16} className="rot-down" />
                </button>
              </>
            )}
            <button
              className="icon-btn"
              onClick={() => removeInput(toolId, f.path)}
              aria-label={t("tool.remove")}
              title={t("tool.remove")}
              disabled={disabled}
            >
              <Icon name="close" size={16} />
            </button>
          </li>
        ))}
      </ul>
      {canOrder && <p className="muted small-hint">{t("tool.orderHint")}</p>}
    </>
  );
}
