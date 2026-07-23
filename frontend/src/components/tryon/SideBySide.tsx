import type { TryOnResponse } from "../../types";

interface SideBySideProps {
  /** The try-on response containing both original and composite URLs */
  result: TryOnResponse;
  /** Callback when user wants to go back to the result view */
  onBack?: () => void;
}

/**
 * Side-by-side comparison of original photo and try-on composite (Requirement 6.7).
 * Allows the user to compare how the jewelry looks versus their original photo.
 */
export default function SideBySide({ result, onBack }: SideBySideProps) {
  return (
    <div className="side-by-side">
      <h3>Comparison View</h3>

      <div className="side-by-side__container">
        <figure className="side-by-side__panel">
          <img
            src={result.original_photo_url}
            alt="Original photo without jewelry"
            className="side-by-side__image"
          />
          <figcaption className="side-by-side__label">Original</figcaption>
        </figure>

        <figure className="side-by-side__panel">
          <img
            src={result.composite_image_url}
            alt={`Try-on result with ${result.jewelry_type_detected} on ${result.placement_body_part}`}
            className="side-by-side__image"
          />
          <figcaption className="side-by-side__label">With Jewelry</figcaption>
        </figure>
      </div>

      <div className="side-by-side__details">
        <p>
          <strong>{result.jewelry_type_detected}</strong> placed on{" "}
          <strong>{result.placement_body_part}</strong>
        </p>
      </div>

      {onBack && (
        <button
          type="button"
          className="side-by-side__btn"
          onClick={onBack}
          aria-label="Go back to try-on result view"
        >
          Back to Result
        </button>
      )}
    </div>
  );
}
