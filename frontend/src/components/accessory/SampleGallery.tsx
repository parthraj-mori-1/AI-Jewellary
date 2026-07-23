import { useEffect, useState } from "react";
import api from "../../services/api";
import "./SampleGallery.css";

interface SampleItem {
  id: string;
  image_url: string;
  jewelry_type: string;
}

interface SampleGalleryProps {
  onSelect: (sampleId: string) => void;
  selectedId: string | null;
  disabled?: boolean;
}

export default function SampleGallery({
  onSelect,
  selectedId,
  disabled = false,
}: SampleGalleryProps) {
  const [samples, setSamples] = useState<SampleItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function fetchSamples() {
      setLoading(true);
      setError(null);
      try {
        const response = await api.get<SampleItem[]>("/accessories/samples");
        if (!cancelled) {
          setSamples(response.data);
        }
      } catch (err) {
        if (!cancelled) {
          setError("Failed to load sample gallery. Please try again.");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    fetchSamples();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div className="sample-gallery sample-gallery--loading" aria-busy="true">
        <p>Loading samples...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="sample-gallery sample-gallery--error" role="alert">
        <p>{error}</p>
      </div>
    );
  }

  if (samples.length === 0) {
    return (
      <div className="sample-gallery sample-gallery--empty">
        <p>No sample images available.</p>
      </div>
    );
  }

  return (
    <div className="sample-gallery">
      <h3 className="sample-gallery__title">Pre-loaded Samples</h3>
      <p className="sample-gallery__subtitle">
        Select a sample jewelry image as a base for accessory matching.
      </p>
      <div className="sample-gallery__grid" role="listbox" aria-label="Sample jewelry images">
        {samples.map((sample) => {
          const isSelected = selectedId === sample.id;
          return (
            <button
              key={sample.id}
              type="button"
              role="option"
              aria-selected={isSelected}
              className={`sample-gallery__item ${isSelected ? "sample-gallery__item--selected" : ""}`}
              onClick={() => onSelect(sample.id)}
              disabled={disabled}
              aria-label={`Select ${sample.jewelry_type} sample`}
            >
              <img
                src={sample.image_url}
                alt={`${sample.jewelry_type} sample`}
                className="sample-gallery__image"
                loading="lazy"
              />
              <span className="sample-gallery__type">{sample.jewelry_type}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
