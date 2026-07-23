import type { DesignImage } from "../../types";

export interface DesignSelectorProps {
  selectedDesign: DesignImage | null;
  onApprove: (design: DesignImage) => void;
  onClear: () => void;
  isApproving: boolean;
}

export default function DesignSelector({
  selectedDesign,
  onApprove,
  onClear,
  isApproving,
}: DesignSelectorProps) {
  if (!selectedDesign) {
    return null;
  }

  return (
    <div className="design-selector" role="region" aria-label="Selected design actions">
      <div className="design-selector__preview">
        <img
          src={selectedDesign.url}
          alt="Selected jewelry design"
          className="design-selector__image"
        />
      </div>
      <div className="design-selector__info">
        <h4 className="design-selector__title">Selected Design</h4>
        <p className="design-selector__description">
          Approve this design to proceed with material customization, accessory matching,
          resource identification, and cost estimation.
        </p>
        <div className="design-selector__actions">
          <button
            type="button"
            className="design-selector__approve-btn"
            onClick={() => onApprove(selectedDesign)}
            disabled={isApproving}
          >
            {isApproving ? (
              <span className="design-selector__loading">
                <span className="design-selector__spinner" aria-hidden="true" />
                Approving…
              </span>
            ) : (
              <>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
                  <polyline points="20 6 9 17 4 12" />
                </svg>
                Approve Design
              </>
            )}
          </button>
          <button
            type="button"
            className="design-selector__clear-btn"
            onClick={onClear}
            disabled={isApproving}
          >
            Clear Selection
          </button>
        </div>
      </div>
    </div>
  );
}
