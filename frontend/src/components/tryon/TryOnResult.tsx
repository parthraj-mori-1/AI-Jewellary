import type { TryOnResponse } from "../../types";

interface TryOnResultProps {
  /** The try-on response containing composite image details */
  result: TryOnResponse;
  /** Callback when user wants to compare side-by-side */
  onCompare?: () => void;
  /** Callback when user wants to try a different design */
  onTryAnother?: () => void;
}

/**
 * Displays the composite try-on image result (Requirement 6.1).
 * Shows detected jewelry type and placement body part info.
 */
export default function TryOnResult({
  result,
  onCompare,
  onTryAnother,
}: TryOnResultProps) {
  return (
    <div className="tryon-result">
      <h3>Try-On Result</h3>

      <div className="tryon-result__image-container">
        <img
          src={result.composite_image_url}
          alt={`Virtual try-on showing ${result.jewelry_type_detected} on ${result.placement_body_part}`}
          className="tryon-result__image"
        />
      </div>

      <div className="tryon-result__details">
        <dl className="tryon-result__info">
          <dt>Jewelry Type</dt>
          <dd>{result.jewelry_type_detected}</dd>
          <dt>Placement</dt>
          <dd>{result.placement_body_part}</dd>
        </dl>
      </div>

      <div className="tryon-result__actions">
        {onCompare && (
          <button
            type="button"
            className="tryon-result__btn tryon-result__btn--compare"
            onClick={onCompare}
            aria-label="Compare original photo with try-on result side by side"
          >
            Compare Side by Side
          </button>
        )}
        {onTryAnother && (
          <button
            type="button"
            className="tryon-result__btn tryon-result__btn--another"
            onClick={onTryAnother}
            aria-label="Try on a different jewelry design"
          >
            Try Another Design
          </button>
        )}
      </div>
    </div>
  );
}
