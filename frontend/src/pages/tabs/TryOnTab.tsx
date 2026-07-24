import { useState, useCallback, useMemo } from "react";
import PhotoUpload from "../../components/tryon/PhotoUpload";
import TryOnResult from "../../components/tryon/TryOnResult";
import SideBySide from "../../components/tryon/SideBySide";
import { useDesignSession } from "../../hooks/useDesignSession";
import { toS3Url } from "../../utils/s3url";
import type { DesignImage, TryOnResponse } from "../../types";
import "./TryOnTab.css";

interface TryOnTabProps {
  selectedDesign: DesignImage | null;
}

type ViewMode = "upload" | "result" | "compare";

export function TryOnTab({ selectedDesign }: TryOnTabProps) {
  const { session } = useDesignSession();
  const [tryOnResult, setTryOnResult] = useState<TryOnResponse | null>(null);
  const [hasUploadedPhoto, setHasUploadedPhoto] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>("upload");

  // Allow user to pick any design from session (not just the "selected" one)
  const [chosenDesign, setChosenDesign] = useState<DesignImage | null>(null);

  // All available designs from session (designs + material changes + accessories)
  const sessionDesigns = useMemo(() => {
    if (!session?.items) return [];
    return session.items
      .filter((item) =>
        ["design", "material_change", "accessory_match"].includes(item.item_type)
      )
      .map((item) => ({
        image_id: item.item_id,
        url: toS3Url(item.image_url),
        thumbnail_url: toS3Url(item.image_url),
        created_at: item.created_at,
        item_type: item.item_type,
      }));
  }, [session]);

  // The active design for try-on (chosen from picker OR the global selected)
  const activeDesign = chosenDesign || selectedDesign;

  const handleTryOnComplete = useCallback((result: TryOnResponse) => {
    setTryOnResult(result);
    setHasUploadedPhoto(true);
    setViewMode("result");
  }, []);

  const handleCompare = useCallback(() => {
    setViewMode("compare");
  }, []);

  const handleBackFromCompare = useCallback(() => {
    setViewMode("result");
  }, []);

  const handleTryAnother = useCallback(() => {
    setViewMode("upload");
    setTryOnResult(null);
  }, []);

  const handleChooseDesign = useCallback((design: typeof sessionDesigns[0]) => {
    setChosenDesign({
      image_id: design.image_id,
      url: design.url,
      thumbnail_url: design.thumbnail_url,
      created_at: design.created_at,
    });
    // Reset result when changing design
    setViewMode("upload");
    setTryOnResult(null);
  }, []);

  if (sessionDesigns.length === 0 && !selectedDesign) {
    return (
      <div className="tryon-tab">
        <h2>Virtual Try-On</h2>
        <p className="tab-empty-state">
          Please generate or select a jewelry design first to try it on your photo.
        </p>
      </div>
    );
  }

  return (
    <div className="tryon-tab">
      <h2>Virtual Try-On</h2>
      <p className="tab-description">
        Choose a jewelry design below, then upload your photo to see how it looks on you.
      </p>

      {/* Design Picker — all session designs */}
      {sessionDesigns.length > 0 && (
        <div className="tryon-tab__design-picker">
          <h3 className="tryon-tab__subtitle">Choose Jewelry to Try On</h3>
          <div className="tryon-tab__designs-grid">
            {sessionDesigns.map((design) => (
              <button
                key={design.image_id}
                type="button"
                className={`tryon-tab__design-card ${activeDesign?.image_id === design.image_id ? "tryon-tab__design-card--active" : ""}`}
                onClick={() => handleChooseDesign(design)}
              >
                <img
                  src={design.url}
                  alt={`${design.item_type} design`}
                  className="tryon-tab__design-img"
                  loading="lazy"
                />
                {activeDesign?.image_id === design.image_id && (
                  <span className="tryon-tab__active-badge">Selected</span>
                )}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Selected Jewelry Preview */}
      {activeDesign && (
        <>
          <div className="tryon-tab__selected-jewelry">
            <div className="tryon-tab__jewelry-card">
              <img
                src={activeDesign.url}
                alt="Selected jewelry for try-on"
                className="tryon-tab__jewelry-image"
              />
              <div className="tryon-tab__jewelry-info">
                <span className="tryon-tab__jewelry-badge">✓ Ready for try-on</span>
                <p className="tryon-tab__jewelry-hint">
                  This jewelry will be placed on your photo using AI
                </p>
              </div>
            </div>
          </div>

          {/* Upload / Result Section */}
          <div className="tryon-tab__content">
            {viewMode === "upload" && (
              <PhotoUpload
                jewelryImageId={activeDesign.image_id}
                onTryOnComplete={handleTryOnComplete}
                hasExistingPhoto={hasUploadedPhoto}
              />
            )}

            {viewMode === "result" && tryOnResult && (
              <TryOnResult
                result={tryOnResult}
                onCompare={handleCompare}
                onTryAnother={handleTryAnother}
              />
            )}

            {viewMode === "compare" && tryOnResult && (
              <SideBySide
                result={tryOnResult}
                onBack={handleBackFromCompare}
              />
            )}
          </div>
        </>
      )}
    </div>
  );
}
