import type { DesignImage } from "../../types";

export interface DesignGalleryProps {
  designs: DesignImage[];
  isLoading: boolean;
  selectedId?: string;
  onSelect: (design: DesignImage) => void;
  error?: { message: string; suggestion?: string } | null;
}

export default function DesignGallery({
  designs,
  isLoading,
  selectedId,
  onSelect,
  error,
}: DesignGalleryProps) {
  if (error) {
    return (
      <div className="design-gallery__error" role="alert">
        <div className="design-gallery__error-icon" aria-hidden="true">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
        </div>
        <p className="design-gallery__error-message">{error.message}</p>
        {error.suggestion && (
          <p className="design-gallery__error-suggestion">
            <strong>Suggestion:</strong> {error.suggestion}
          </p>
        )}
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="design-gallery design-gallery--loading" aria-live="polite" aria-busy="true">
        <p className="design-gallery__loading-text">Generating your jewelry designs…</p>
        <p className="design-gallery__loading-subtext">This may take up to 30 seconds</p>
        <div className="design-gallery__grid">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="design-gallery__placeholder" aria-hidden="true">
              <div className="design-gallery__placeholder-shimmer" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (designs.length === 0) {
    return (
      <div className="design-gallery design-gallery--empty">
        <p className="design-gallery__empty-text">
          Submit a description to generate jewelry design concepts
        </p>
      </div>
    );
  }

  return (
    <div className="design-gallery" role="region" aria-label="Generated jewelry designs">
      <h3 className="design-gallery__title">Generated Designs</h3>
      <p className="design-gallery__subtitle">Click a design to select it for further customization</p>
      <div className="design-gallery__grid">
        {designs.map((design) => (
          <button
            key={design.image_id}
            type="button"
            className={`design-gallery__item ${selectedId === design.image_id ? "design-gallery__item--selected" : ""}`}
            onClick={() => onSelect(design)}
            aria-label={`Design ${design.image_id}${selectedId === design.image_id ? " (selected)" : ""}`}
            aria-pressed={selectedId === design.image_id}
          >
            <img
              src={design.url}
              alt={`Generated jewelry design`}
              className="design-gallery__image"
              loading="lazy"
            />
            {selectedId === design.image_id && (
              <div className="design-gallery__selected-badge" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              </div>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}
