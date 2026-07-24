import { useMemo } from "react";
import type { SessionItem } from "../../types";
import type { SessionExpiryInfo } from "../../hooks/useDesignSession";
import { toS3Url } from "../../utils/s3url";
import "./SessionHistory.css";

export interface SessionHistoryProps {
  items: SessionItem[];
  expiryInfo: SessionExpiryInfo;
  isAtItemLimit: boolean;
  onSelectItem: (itemId: string) => void;
  onDeleteItem?: (itemId: string) => void;
  onRefresh?: () => void;
}

/** Formats remaining time in a human-readable way */
function formatRemainingTime(ms: number): string {
  if (ms <= 0) return "Expired";
  const totalMinutes = Math.floor(ms / 60_000);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m`;
}

/** Maps item_type to a compact label */
function getItemTypeLabel(itemType: string): string {
  switch (itemType) {
    case "design":
      return "Design";
    case "material_change":
      return "Material";
    case "accessory_match":
      return "Accessory";
    case "resource_id":
      return "Resource";
    case "tryon":
      return "Try-On";
    default:
      return itemType;
  }
}

/** Returns a badge color class for each item type */
function getTypeBadgeClass(itemType: string): string {
  switch (itemType) {
    case "design":
      return "session-card__badge--design";
    case "material_change":
      return "session-card__badge--material";
    case "accessory_match":
      return "session-card__badge--accessory";
    case "resource_id":
      return "session-card__badge--resource";
    case "tryon":
      return "session-card__badge--tryon";
    default:
      return "";
  }
}

/**
 * SessionHistory displays a compact, scrollable list of session items.
 * Each item is a single-row card with thumbnail, type label, time, and actions.
 *
 * Requirements: 7.1, 7.2, 7.3, 7.4, 7.6
 */
export function SessionHistory({
  items,
  expiryInfo,
  isAtItemLimit,
  onSelectItem,
  onDeleteItem,
  onRefresh,
}: SessionHistoryProps) {
  // Filter out internal items
  const visibleItems = useMemo(
    () => items.filter((item) => !["tryon_photo", "session_metadata"].includes(item.item_type)),
    [items]
  );

  const sortedItems = useMemo(
    () => [...visibleItems].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()),
    [visibleItems]
  );

  return (
    <div className="session-history" role="region" aria-label="Session History">
      {/* Top info bar: item count + refresh + expiry */}
      <div className="session-history__info-bar">
        <span className="session-history__count">
          {visibleItems.length}/50 items
        </span>
        {onRefresh && (
          <button
            type="button"
            className="session-card__btn session-card__btn--select"
            onClick={onRefresh}
            title="Refresh session"
            style={{ padding: "3px 8px", fontSize: "11px" }}
          >
            ↻ Refresh
          </button>
        )}
        {expiryInfo.isExpiringSoon && !expiryInfo.isExpired && (
          <span className="session-history__expiry-badge" title="Session expiring soon">
            ⏳ {formatRemainingTime(expiryInfo.remainingMs)}
          </span>
        )}
      </div>

      {/* Alerts */}
      {expiryInfo.isExpired && (
        <div className="session-history__alert session-history__alert--expired" role="alert">
          ⚠️ Session expired. Start a new session.
        </div>
      )}

      {isAtItemLimit && (
        <div className="session-history__alert session-history__alert--limit" role="alert">
          📋 Item limit reached (50/50). Remove items to continue.
        </div>
      )}

      {/* Scrollable card list */}
      {sortedItems.length === 0 ? (
        <p className="session-history__empty">
          No items yet. Generate a design to begin.
        </p>
      ) : (
        <div className="session-history__list" aria-label="Session items">
          {sortedItems.map((item) => (
            <div
              key={item.item_id}
              className={`session-card ${item.is_selected ? "session-card--selected" : ""}`}
            >
              {/* Thumbnail */}
              <img
                src={toS3Url(item.image_url)}
                alt={`${getItemTypeLabel(item.item_type)} thumbnail`}
                className="session-card__thumb"
                loading="lazy"
              />

              {/* Info */}
              <div className="session-card__info">
                <span className={`session-card__badge ${getTypeBadgeClass(item.item_type)}`}>
                  {getItemTypeLabel(item.item_type)}
                </span>
                <time className="session-card__time" dateTime={item.created_at}>
                  {new Date(item.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                </time>
              </div>

              {/* Actions */}
              <div className="session-card__actions">
                {item.is_selected ? (
                  <button
                    type="button"
                    className="session-card__btn session-card__btn--unselect"
                    onClick={() => onSelectItem(item.item_id)}
                    aria-label="Deactivate this item"
                    title="Click to deactivate"
                  >
                    ✓ Active
                  </button>
                ) : (
                  <button
                    type="button"
                    className="session-card__btn session-card__btn--select"
                    onClick={() => onSelectItem(item.item_id)}
                    aria-label={`Use this ${getItemTypeLabel(item.item_type)} item`}
                    title="Use This"
                  >
                    Use This
                  </button>
                )}
                {onDeleteItem && (
                  <button
                    type="button"
                    className="session-card__btn session-card__btn--delete"
                    onClick={() => onDeleteItem(item.item_id)}
                    aria-label={`Delete ${getItemTypeLabel(item.item_type)} item`}
                    title="Delete"
                  >
                    ✕
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default SessionHistory;
