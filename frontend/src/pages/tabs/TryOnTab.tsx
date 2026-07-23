import { useState, useCallback } from "react";
import PhotoUpload from "../../components/tryon/PhotoUpload";
import TryOnResult from "../../components/tryon/TryOnResult";
import SideBySide from "../../components/tryon/SideBySide";
import type { DesignImage, TryOnResponse } from "../../types";
import "./TryOnTab.css";

interface TryOnTabProps {
  selectedDesign: DesignImage | null;
}

type ViewMode = "upload" | "result" | "compare";

export function TryOnTab({ selectedDesign }: TryOnTabProps) {
  const [tryOnResult, setTryOnResult] = useState<TryOnResponse | null>(null);
  const [hasUploadedPhoto, setHasUploadedPhoto] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>("upload");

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

  if (!selectedDesign) {
    return (
      <div className="tryon-tab">
        <h2>Virtual Try-On</h2>
        <p className="tab-empty-state">
          Please select a jewelry design first to try it on your photo.
        </p>
      </div>
    );
  }

  return (
    <div className="tryon-tab">
      <h2>Virtual Try-On</h2>
      <p className="tab-description">
        See how your selected jewelry looks on you. Upload a photo and we'll place the jewelry realistically.
      </p>

      {/* Selected Jewelry Preview */}
      <div className="tryon-tab__selected-jewelry">
        <h3 className="tryon-tab__subtitle">Selected Jewelry</h3>
        <div className="tryon-tab__jewelry-card">
          <img
            src={selectedDesign.url}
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
            jewelryImageId={selectedDesign.image_id}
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
    </div>
  );
}
