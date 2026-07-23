import { useState } from "react";
import api from "../../services/api";
import type {
  AccessoryType,
  AccessoryMatchResponse,
  DesignImage,
} from "../../types";
import AccessoryTypeSelector from "./AccessoryTypeSelector";
import SampleGallery from "./SampleGallery";
import AccessoryResults from "./AccessoryResults";
import "./AccessoryMatchForm.css";

type SourceMode = "upload" | "session-design" | "sample";

interface SessionDesign {
  image_id: string;
  url: string;
  thumbnail_url: string;
}

interface AccessoryMatchFormProps {
  /** Designs available from current session (Design_Generator or Material_Customizer output) */
  sessionDesigns?: SessionDesign[];
  /** Callback when a matched design is selected for further actions */
  onSelectDesign?: (image: DesignImage) => void;
}

const MAX_RETRIES = 3;

export default function AccessoryMatchForm({
  sessionDesigns = [],
  onSelectDesign,
}: AccessoryMatchFormProps) {
  // Source mode state
  const [sourceMode, setSourceMode] = useState<SourceMode>("upload");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadPreview, setUploadPreview] = useState<string | null>(null);
  const [selectedSessionDesignId, setSelectedSessionDesignId] = useState<string | null>(null);
  const [selectedSampleId, setSelectedSampleId] = useState<string | null>(null);

  // Accessory type selection
  const [selectedTypes, setSelectedTypes] = useState<AccessoryType[]>([]);

  // Results and loading state
  const [results, setResults] = useState<AccessoryMatchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Retry state for style identification failure (req 3.6)
  const [retryCount, setRetryCount] = useState(0);
  const [isRetryable, setIsRetryable] = useState(false);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    setUploadFile(file);
    if (file) {
      const url = URL.createObjectURL(file);
      setUploadPreview(url);
    } else {
      setUploadPreview(null);
    }
    setError(null);
  };

  const canSubmit = (): boolean => {
    if (selectedTypes.length === 0) return false;
    if (sourceMode === "upload" && !uploadFile) return false;
    if (sourceMode === "session-design" && !selectedSessionDesignId) return false;
    if (sourceMode === "sample" && !selectedSampleId) return false;
    return true;
  };

  const handleSubmit = async () => {
    if (!canSubmit()) return;

    setLoading(true);
    setError(null);
    setIsRetryable(false);

    try {
      const formData = new FormData();
      formData.append("accessory_types", selectedTypes.join(","));

      if (sourceMode === "upload" && uploadFile) {
        formData.append("image", uploadFile);
      } else if (sourceMode === "session-design" && selectedSessionDesignId) {
        formData.append("source_image_id", selectedSessionDesignId);
      } else if (sourceMode === "sample" && selectedSampleId) {
        formData.append("sample_id", selectedSampleId);
      }

      const response = await api.post<AccessoryMatchResponse>(
        "/accessories/match",
        formData,
        { headers: { "Content-Type": "multipart/form-data" } }
      );

      console.log("Accessory match response:", response.data);
      setResults(response.data);
      setRetryCount(0);
      setIsRetryable(false);
    } catch (err: unknown) {
      console.error("Accessory match error:", err);
      const axiosErr = err as { response?: { status?: number; data?: { error?: { code?: string; message?: string } } } };
      
      // If we got a 200 response, the error might be in parsing
      if (axiosErr.response?.status === 200) {
        console.log("Got 200 but error in processing response:", axiosErr.response?.data);
        setError("Response received but could not process results. Check console.");
      } else {
        const errCode = axiosErr.response?.data?.error?.code;
        const errMessage =
          axiosErr.response?.data?.error?.message ||
          "Failed to generate matching accessories.";

        if (errCode === "STYLE_IDENTIFICATION_FAILED") {
          const newRetryCount = retryCount + 1;
          setRetryCount(newRetryCount);

          if (newRetryCount >= MAX_RETRIES) {
            setError(
              "Unable to identify the style of the provided jewelry after 3 attempts. Please try a different image or provide a clearer photo."
            );
            setIsRetryable(false);
          } else {
            setError(
              `Style could not be determined (attempt ${newRetryCount}/${MAX_RETRIES}). Please provide an additional text description or upload a clearer image.`
            );
            setIsRetryable(true);
          }
        } else {
          setError(errMessage);
          setIsRetryable(false);
        }
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="accessory-match-form">
      <h2 className="accessory-match-form__title">Accessory Matching</h2>
      <p className="accessory-match-form__description">
        Generate matching accessories based on an existing jewelry piece.
      </p>

      {/* Source mode tabs */}
      <div className="accessory-match-form__source-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={sourceMode === "upload"}
          className={`accessory-match-form__tab ${sourceMode === "upload" ? "accessory-match-form__tab--active" : ""}`}
          onClick={() => setSourceMode("upload")}
        >
          Upload Image
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={sourceMode === "session-design"}
          className={`accessory-match-form__tab ${sourceMode === "session-design" ? "accessory-match-form__tab--active" : ""}`}
          onClick={() => setSourceMode("session-design")}
          disabled={sessionDesigns.length === 0}
        >
          Session Design
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={sourceMode === "sample"}
          className={`accessory-match-form__tab ${sourceMode === "sample" ? "accessory-match-form__tab--active" : ""}`}
          onClick={() => setSourceMode("sample")}
        >
          Sample Gallery
        </button>
      </div>

      {/* Source content by mode */}
      <div className="accessory-match-form__source-panel" role="tabpanel">
        {sourceMode === "upload" && (
          <div className="accessory-match-form__upload">
            <label className="accessory-match-form__upload-label">
              <span>Upload a jewelry image (JPEG, PNG, WebP, max 10MB)</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handleFileChange}
                disabled={loading}
              />
            </label>
            {uploadPreview && (
              <img
                src={uploadPreview}
                alt="Upload preview"
                className="accessory-match-form__preview"
              />
            )}
          </div>
        )}

        {sourceMode === "session-design" && (
          <div className="accessory-match-form__session-designs">
            {sessionDesigns.length === 0 ? (
              <p className="accessory-match-form__no-designs">
                No designs available in your current session. Generate designs first.
              </p>
            ) : (
              <div className="accessory-match-form__designs-grid" role="listbox" aria-label="Session designs">
                {sessionDesigns.map((design) => (
                  <button
                    key={design.image_id}
                    type="button"
                    role="option"
                    aria-selected={selectedSessionDesignId === design.image_id}
                    className={`accessory-match-form__design-card ${selectedSessionDesignId === design.image_id ? "accessory-match-form__design-card--selected" : ""}`}
                    onClick={() => setSelectedSessionDesignId(design.image_id)}
                    disabled={loading}
                  >
                    <img
                      src={design.thumbnail_url || design.url}
                      alt="Session design"
                      className="accessory-match-form__design-img"
                    />
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {sourceMode === "sample" && (
          <SampleGallery
            onSelect={setSelectedSampleId}
            selectedId={selectedSampleId}
            disabled={loading}
          />
        )}
      </div>

      {/* Accessory type selection */}
      <AccessoryTypeSelector
        selected={selectedTypes}
        onChange={setSelectedTypes}
        disabled={loading}
      />

      {/* Error message and retry prompt */}
      {error && (
        <div className="accessory-match-form__error" role="alert">
          <p>{error}</p>
          {isRetryable && (
            <button
              type="button"
              className="accessory-match-form__retry-btn"
              onClick={handleSubmit}
              disabled={loading}
            >
              Retry ({retryCount}/{MAX_RETRIES})
            </button>
          )}
        </div>
      )}

      {/* Submit button */}
      <button
        type="button"
        className="accessory-match-form__submit"
        onClick={handleSubmit}
        disabled={!canSubmit() || loading}
      >
        {loading ? "Generating matches..." : "Generate Matching Accessories"}
      </button>

      {/* Results */}
      {results && (
        <AccessoryResults
          matches={results.matches}
          onSelectDesign={onSelectDesign}
        />
      )}
    </div>
  );
}
