import { useState } from "react";
import type { AccessoryType, DesignImage } from "../../types";
import "./AccessoryResults.css";

const TYPE_LABELS: Record<string, string> = {
  ring: "Ring",
  nose_ring: "Nose Ring",
  ear_bali: "Ear Bali",
  bangle: "Bangle",
  necklace: "Necklace",
  pendant: "Pendant",
  earring: "Earring",
};

interface AccessoryResultsProps {
  matches: Record<AccessoryType, DesignImage[]>;
  onSelectDesign?: (image: DesignImage) => void;
}

export default function AccessoryResults({
  matches,
  onSelectDesign,
}: AccessoryResultsProps) {
  const entries = Object.entries(matches) as [AccessoryType, DesignImage[]][];
  const [expanded, setExpanded] = useState<Set<string>>(
    () => new Set(entries.map(([type]) => type))
  );

  const toggleSection = (type: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(type)) {
        next.delete(type);
      } else {
        next.add(type);
      }
      return next;
    });
  };

  if (entries.length === 0) {
    return null;
  }

  return (
    <div className="accessory-results">
      <h3 className="accessory-results__title">Matched Accessories</h3>
      <div className="accessory-results__sections">
        {entries.map(([type, designs]) => {
          const isExpanded = expanded.has(type);
          const label = TYPE_LABELS[type] || type;
          return (
            <div key={type} className="accessory-results__section">
              <button
                type="button"
                className="accessory-results__section-header"
                onClick={() => toggleSection(type)}
                aria-expanded={isExpanded}
                aria-controls={`accessory-section-${type}`}
              >
                <span className="accessory-results__section-label">
                  {label}
                </span>
                <span className="accessory-results__section-count">
                  {designs.length} design{designs.length !== 1 ? "s" : ""}
                </span>
                <span
                  className={`accessory-results__chevron ${isExpanded ? "accessory-results__chevron--open" : ""}`}
                  aria-hidden="true"
                >
                  ▸
                </span>
              </button>
              {isExpanded && (
                <div
                  id={`accessory-section-${type}`}
                  className="accessory-results__grid"
                  role="list"
                >
                  {designs.map((design) => (
                    <div
                      key={design.image_id}
                      className="accessory-results__card"
                      role="listitem"
                    >
                      <img
                        src={design.thumbnail_url || design.url}
                        alt={`${label} design`}
                        className="accessory-results__image"
                        loading="lazy"
                      />
                      {onSelectDesign && (
                        <button
                          type="button"
                          className="accessory-results__select-btn"
                          onClick={() => onSelectDesign(design)}
                          aria-label={`Select ${label} design ${design.image_id}`}
                        >
                          Select
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
