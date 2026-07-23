import { useState, useCallback } from "react";
import { DesignInput, DesignGallery, DesignSelector } from "../../components/design";
import api from "../../services/api";
import type { DesignImage, DesignResponse } from "../../types";

interface DesignTabProps {
  onDesignSelect: (design: DesignImage) => void;
  selectedDesign: DesignImage | null;
  onRefreshSession: () => Promise<void>;
}

export function DesignTab({ onDesignSelect, selectedDesign, onRefreshSession }: DesignTabProps) {
  const [designs, setDesigns] = useState<DesignImage[]>([]);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isApproving, setIsApproving] = useState(false);
  const [error, setError] = useState<{ message: string; suggestion?: string } | null>(null);

  // Refine state
  const [refinementPrompt, setRefinementPrompt] = useState("");
  const [isRefining, setIsRefining] = useState(false);
  const [refineError, setRefineError] = useState<string | null>(null);

  const handleSubmit = useCallback(async (textPrompt: string, image?: File) => {
    setIsGenerating(true);
    setError(null);
    setDesigns([]);

    try {
      const formData = new FormData();
      formData.append("text_prompt", textPrompt);
      if (image) {
        formData.append("image", image);
      }

      const response = await api.post<DesignResponse>("/designs/generate", formData, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 35000, // 35s to allow for 30s generation + network
      });

      setDesigns(response.data.designs);
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { data?: { error?: { message?: string; details?: { suggestion?: string } } } } };
        setError({
          message: axiosErr.response?.data?.error?.message || "Failed to generate designs.",
          suggestion: axiosErr.response?.data?.error?.details?.suggestion,
        });
      } else {
        setError({ message: "Failed to generate designs. Please try again." });
      }
    } finally {
      setIsGenerating(false);
    }
  }, []);

  const handleApprove = useCallback(async (design: DesignImage) => {
    setIsApproving(true);
    try {
      await api.post(`/session/select/${design.image_id}`);
      onDesignSelect(design);
      await onRefreshSession();
    } catch {
      // Selection may still work locally
      onDesignSelect(design);
    } finally {
      setIsApproving(false);
    }
  }, [onDesignSelect, onRefreshSession]);

  const handleClear = useCallback(() => {
    onDesignSelect(null as unknown as DesignImage);
  }, [onDesignSelect]);

  const handleRefine = useCallback(async () => {
    if (!selectedDesign || !refinementPrompt.trim()) return;

    setIsRefining(true);
    setRefineError(null);

    try {
      const formData = new FormData();
      formData.append("design_image_id", selectedDesign.image_id);
      formData.append("refinement_prompt", refinementPrompt.trim());

      const response = await api.post<DesignResponse>("/designs/refine", formData, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 35000,
      });

      // Add the refined design to the gallery
      setDesigns((prev) => [...prev, ...response.data.designs]);
      setRefinementPrompt("");
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { data?: { error?: { message?: string } } } };
        setRefineError(
          axiosErr.response?.data?.error?.message || "Failed to refine design."
        );
      } else {
        setRefineError("Failed to refine design. Please try again.");
      }
    } finally {
      setIsRefining(false);
    }
  }, [selectedDesign, refinementPrompt]);

  return (
    <div className="design-tab">
      <h2>Generate Jewelry Designs</h2>
      <p className="tab-description">
        Upload a sketch or reference image with a text description to generate 4 unique jewelry designs.
      </p>

      <DesignInput onSubmit={handleSubmit} isLoading={isGenerating} />

      <DesignGallery
        designs={designs}
        isLoading={isGenerating}
        selectedId={selectedDesign?.image_id}
        onSelect={onDesignSelect}
        error={error}
      />

      <DesignSelector
        selectedDesign={selectedDesign}
        onApprove={handleApprove}
        onClear={handleClear}
        isApproving={isApproving}
      />

      {selectedDesign && (
        <div className="refine-section" style={{ marginTop: "1.5rem" }}>
          <h3>Refine Design</h3>
          <p className="refine-description" style={{ color: "#666", marginBottom: "0.75rem" }}>
            Describe changes to your selected design (e.g., "add ruby stones", "make it more ornate").
          </p>
          <div style={{ display: "flex", gap: "0.5rem", alignItems: "flex-start" }}>
            <input
              type="text"
              value={refinementPrompt}
              onChange={(e) => setRefinementPrompt(e.target.value)}
              placeholder="Describe changes to your selected design..."
              disabled={isRefining}
              maxLength={500}
              minLength={10}
              style={{
                flex: 1,
                padding: "0.6rem 0.75rem",
                borderRadius: "6px",
                border: "1px solid #ccc",
                fontSize: "0.95rem",
              }}
            />
            <button
              onClick={handleRefine}
              disabled={isRefining || refinementPrompt.trim().length < 10}
              style={{
                padding: "0.6rem 1.2rem",
                borderRadius: "6px",
                border: "none",
                background: isRefining || refinementPrompt.trim().length < 10 ? "#ccc" : "#6c47ff",
                color: "#fff",
                fontWeight: 600,
                cursor: isRefining || refinementPrompt.trim().length < 10 ? "not-allowed" : "pointer",
                whiteSpace: "nowrap",
              }}
            >
              {isRefining ? "Refining..." : "Refine Design"}
            </button>
          </div>
          {refineError && (
            <p style={{ color: "#d32f2f", marginTop: "0.5rem", fontSize: "0.9rem" }}>
              {refineError}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
