import { useState } from "react";
import type { MaterialType } from "../../types";
import { MaterialType as MaterialTypeEnum } from "../../types";

/**
 * Display labels for each material type.
 */
const MATERIAL_LABELS: Record<MaterialType, string> = {
  [MaterialTypeEnum.YELLOW_GOLD]: "Yellow Gold",
  [MaterialTypeEnum.WHITE_GOLD]: "White Gold",
  [MaterialTypeEnum.ROSE_GOLD]: "Rose Gold",
  [MaterialTypeEnum.SILVER]: "Silver",
  [MaterialTypeEnum.PLATINUM]: "Platinum",
};

export interface VersionHistoryEntry {
  imageId: string;
  imageUrl: string;
  material: MaterialType;
  timestamp?: string;
}

export interface MaterialPreviewProps {
  /** URL of the original design image */
  originalImageUrl: string;
  /** URL of the current material-changed image */
  currentImageUrl?: string;
  /** The material currently applied */
  currentMaterial?: MaterialType;
  /** Full version history of all material changes (Requirement 2.5) */
  versionHistory: VersionHistoryEntry[];
  /** Callback when user reverts to a previous version */
  onRevert?: (entry: VersionHistoryEntry) => void;
  /** Alternative materials to display on failure (Requirement 2.4) */
  alternativeMaterials?: MaterialType[];
  /** Error message to display when material change fails */
  errorMessage?: string;
  /** Callback when user selects an alternative material */
  onAlternativeSelect?: (material: MaterialType) => void;
}

/**
 * MaterialPreview shows a before/after comparison of the original design
 * and the material-changed version. Includes a version history strip for
 * reverting to any prior material version, and displays alternative
 * material suggestions on failure.
 *
 * Validates: Requirements 2.3, 2.4, 2.5
 */
export function MaterialPreview({
  originalImageUrl,
  currentImageUrl,
  currentMaterial,
  versionHistory,
  onRevert,
  alternativeMaterials,
  errorMessage,
  onAlternativeSelect,
}: MaterialPreviewProps) {
  const [activeView, setActiveView] = useState<"side-by-side" | "overlay">(
    "side-by-side"
  );

  return (
    <div className="material-preview">
      {/* Before/After Comparison Section - Requirement 2.3 */}
      <div className="material-preview__comparison">
        <div className="material-preview__header">
          <h3 className="material-preview__title">Material Preview</h3>
          <div className="material-preview__view-toggle" role="group" aria-label="View mode">
            <button
              type="button"
              className={`material-preview__toggle-btn ${
                activeView === "side-by-side" ? "material-preview__toggle-btn--active" : ""
              }`}
              onClick={() => setActiveView("side-by-side")}
              aria-pressed={activeView === "side-by-side"}
            >
              Side by Side
            </button>
            <button
              type="button"
              className={`material-preview__toggle-btn ${
                activeView === "overlay" ? "material-preview__toggle-btn--active" : ""
              }`}
              onClick={() => setActiveView("overlay")}
              aria-pressed={activeView === "overlay"}
            >
              Overlay
            </button>
          </div>
        </div>

        {activeView === "side-by-side" ? (
          <div className="material-preview__side-by-side">
            <figure className="material-preview__figure">
              <img
                src={originalImageUrl}
                alt="Original design"
                className="material-preview__image"
                loading="lazy"
              />
              <figcaption className="material-preview__caption">Original</figcaption>
            </figure>

            {currentImageUrl && (
              <figure className="material-preview__figure">
                <img
                  src={currentImageUrl}
                  alt={`Design in ${currentMaterial ? MATERIAL_LABELS[currentMaterial] : "new material"}`}
                  className="material-preview__image"
                  loading="lazy"
                />
                <figcaption className="material-preview__caption">
                  {currentMaterial ? MATERIAL_LABELS[currentMaterial] : "Modified"}
                </figcaption>
              </figure>
            )}

            {!currentImageUrl && (
              <div className="material-preview__placeholder">
                <p>Select a material to see the comparison</p>
              </div>
            )}
          </div>
        ) : (
          <div className="material-preview__overlay">
            <img
              src={currentImageUrl || originalImageUrl}
              alt={
                currentImageUrl
                  ? `Design in ${currentMaterial ? MATERIAL_LABELS[currentMaterial] : "new material"}`
                  : "Original design"
              }
              className="material-preview__image material-preview__image--full"
              loading="lazy"
            />
            {currentMaterial && (
              <span className="material-preview__overlay-badge">
                {MATERIAL_LABELS[currentMaterial]}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Error + Alternative Materials Section - Requirement 2.4 */}
      {errorMessage && (
        <div className="material-preview__error" role="alert">
          <p className="material-preview__error-message">{errorMessage}</p>
          {alternativeMaterials && alternativeMaterials.length > 0 && (
            <div className="material-preview__alternatives">
              <p className="material-preview__alternatives-label">
                Try these alternatives instead:
              </p>
              <div className="material-preview__alternatives-list">
                {alternativeMaterials.map((material) => (
                  <button
                    key={material}
                    type="button"
                    className="material-preview__alternative-btn"
                    onClick={() => onAlternativeSelect?.(material)}
                    aria-label={`Try ${MATERIAL_LABELS[material]} instead`}
                  >
                    {MATERIAL_LABELS[material]}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Version History Strip - Requirement 2.5 */}
      {versionHistory.length > 0 && (
        <div className="material-preview__history">
          <h4 className="material-preview__history-title">Version History</h4>
          <div
            className="material-preview__history-strip"
            role="list"
            aria-label="Material version history"
          >
            {versionHistory.map((entry, index) => (
              <button
                key={entry.imageId}
                type="button"
                className={`material-preview__history-item ${
                  currentImageUrl === entry.imageUrl
                    ? "material-preview__history-item--active"
                    : ""
                }`}
                onClick={() => onRevert?.(entry)}
                role="listitem"
                aria-label={`Revert to version ${index + 1}: ${MATERIAL_LABELS[entry.material]}`}
                title={`${MATERIAL_LABELS[entry.material]}${entry.timestamp ? ` — ${new Date(entry.timestamp).toLocaleTimeString()}` : ""}`}
              >
                <img
                  src={entry.imageUrl}
                  alt={`Version ${index + 1}: ${MATERIAL_LABELS[entry.material]}`}
                  className="material-preview__history-thumbnail"
                  loading="lazy"
                />
                <span className="material-preview__history-label">
                  {MATERIAL_LABELS[entry.material]}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default MaterialPreview;
