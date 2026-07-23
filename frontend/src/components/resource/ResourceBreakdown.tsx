import { useState } from "react";
import type { IdentifiedResource } from "../../types";
import ManualResourceInput from "./ManualResourceInput";
import "./ResourceBreakdown.css";

interface ResourceBreakdownProps {
  resources: IdentifiedResource[];
  onManualSpecify?: (
    resourceIndex: number,
    name: string,
    type: IdentifiedResource["type"]
  ) => void;
}

/**
 * Displays each identified resource as a card with name, type,
 * confidence bar, and estimated weight/carat range.
 * Resources with confidence < 0.7 are highlighted as "unidentified"
 * with a button to manually specify.
 */
export default function ResourceBreakdown({
  resources,
  onManualSpecify,
}: ResourceBreakdownProps) {
  const [manualInputIndex, setManualInputIndex] = useState<number | null>(null);

  function getConfidenceLabel(confidence: number): string {
    if (confidence >= 0.9) return "High";
    if (confidence >= 0.7) return "Medium";
    return "Low";
  }

  function getConfidenceColor(confidence: number): string {
    if (confidence >= 0.9) return "var(--confidence-high, #22c55e)";
    if (confidence >= 0.7) return "var(--confidence-medium, #eab308)";
    return "var(--confidence-low, #ef4444)";
  }

  function formatRange(range: [number, number] | null, unit: string): string {
    if (!range) return "—";
    return `${range[0].toFixed(2)} – ${range[1].toFixed(2)} ${unit}`;
  }

  function handleManualSubmit(name: string, type: IdentifiedResource["type"]) {
    if (manualInputIndex !== null && onManualSpecify) {
      onManualSpecify(manualInputIndex, name, type);
    }
    setManualInputIndex(null);
  }

  if (resources.length === 0) {
    return (
      <div className="resource-breakdown resource-breakdown--empty">
        <p>No resources identified yet.</p>
      </div>
    );
  }

  return (
    <div className="resource-breakdown">
      <h3 className="resource-breakdown__title">Resource Breakdown</h3>
      <div className="resource-breakdown__grid">
        {resources.map((resource, index) => (
          <div
            key={`${resource.name}-${index}`}
            className={`resource-card ${
              resource.is_unidentified ? "resource-card--unidentified" : ""
            }`}
          >
            <div className="resource-card__header">
              <span className="resource-card__name">{resource.name}</span>
              <span className="resource-card__type">{resource.type}</span>
            </div>

            <div className="resource-card__confidence">
              <div className="resource-card__confidence-label">
                <span>Confidence</span>
                <span>
                  {(resource.confidence * 100).toFixed(0)}% –{" "}
                  {getConfidenceLabel(resource.confidence)}
                </span>
              </div>
              <div
                className="resource-card__confidence-bar"
                role="progressbar"
                aria-valuenow={Math.round(resource.confidence * 100)}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label={`Confidence: ${(resource.confidence * 100).toFixed(0)}%`}
              >
                <div
                  className="resource-card__confidence-fill"
                  style={{
                    width: `${resource.confidence * 100}%`,
                    backgroundColor: getConfidenceColor(resource.confidence),
                  }}
                />
              </div>
            </div>

            <div className="resource-card__estimate">
              {resource.type === "metal" && (
                <span>
                  Weight: {formatRange(resource.estimated_weight_grams, "g")}
                </span>
              )}
              {(resource.type === "gemstone" || resource.type === "diamond") && (
                <span>
                  Carat: {formatRange(resource.estimated_carat, "ct")}
                </span>
              )}
            </div>

            {resource.is_unidentified && (
              <div className="resource-card__unidentified">
                <span className="resource-card__unidentified-badge">
                  Unidentified
                </span>
                <button
                  type="button"
                  className="resource-card__specify-btn"
                  onClick={() => setManualInputIndex(index)}
                >
                  Specify Manually
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      {manualInputIndex !== null && (
        <ManualResourceInput
          onSubmit={handleManualSubmit}
          onCancel={() => setManualInputIndex(null)}
        />
      )}
    </div>
  );
}
