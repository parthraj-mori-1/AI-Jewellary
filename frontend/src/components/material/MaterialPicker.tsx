import { useState } from "react";
import type { MaterialType } from "../../types";
import { MaterialType as MaterialTypeEnum } from "../../types";
import api from "../../services/api";
import type { MaterialChangeResponse } from "../../types";

/**
 * Material color mapping for visual representation of each material type.
 */
const MATERIAL_COLORS: Record<MaterialType, string> = {
  [MaterialTypeEnum.YELLOW_GOLD]: "#FFD700",
  [MaterialTypeEnum.WHITE_GOLD]: "#E8E8E8",
  [MaterialTypeEnum.ROSE_GOLD]: "#B76E79",
  [MaterialTypeEnum.SILVER]: "#C0C0C0",
  [MaterialTypeEnum.PLATINUM]: "#E5E4E2",
};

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

export interface MaterialPickerProps {
  /** The design image ID to apply material changes to */
  designImageId: string;
  /** Currently selected material (if any) */
  selectedMaterial?: MaterialType;
  /** Callback fired when a material change succeeds */
  onMaterialChange?: (response: MaterialChangeResponse) => void;
  /** Callback fired when a material change fails with alternatives */
  onMaterialError?: (error: MaterialChangeError) => void;
  /** Whether the picker is disabled (e.g., during loading) */
  disabled?: boolean;
}

export interface MaterialChangeError {
  message: string;
  alternatives: MaterialType[];
}

/**
 * MaterialPicker displays 5 material option chips (yellow gold, white gold,
 * rose gold, silver, platinum). Clicking a chip triggers a POST request to
 * apply the selected material to the given design.
 *
 * Validates: Requirements 2.1, 2.2
 */
export function MaterialPicker({
  designImageId,
  selectedMaterial,
  onMaterialChange,
  onMaterialError,
  disabled = false,
}: MaterialPickerProps) {
  const [loading, setLoading] = useState<MaterialType | null>(null);

  const handleMaterialSelect = async (material: MaterialType) => {
    if (disabled || loading || material === selectedMaterial) return;

    setLoading(material);

    try {
      const response = await api.post<MaterialChangeResponse>(
        `/designs/${designImageId}/material`,
        {
          design_image_id: designImageId,
          target_material: material,
        }
      );

      onMaterialChange?.(response.data);
    } catch (err: unknown) {
      const error = err as { response?: { data?: { error?: { message?: string; details?: { suggestion?: string } } } } };
      const errorData = error.response?.data?.error;

      // Extract alternative materials from error response (Requirement 2.4)
      const alternatives = extractAlternatives(errorData?.details?.suggestion, material);

      onMaterialError?.({
        message: errorData?.message || "Failed to apply material change",
        alternatives,
      });
    } finally {
      setLoading(null);
    }
  };

  return (
    <div className="material-picker" role="group" aria-label="Material selection">
      <h3 className="material-picker__title">Select Material</h3>
      <div className="material-picker__options">
        {Object.values(MaterialTypeEnum).map((material) => (
          <button
            key={material}
            type="button"
            className={`material-picker__chip ${
              selectedMaterial === material ? "material-picker__chip--selected" : ""
            } ${loading === material ? "material-picker__chip--loading" : ""}`}
            onClick={() => handleMaterialSelect(material)}
            disabled={disabled || loading !== null}
            aria-pressed={selectedMaterial === material}
            aria-label={`Apply ${MATERIAL_LABELS[material]} material`}
            title={MATERIAL_LABELS[material]}
          >
            <span
              className="material-picker__color-swatch"
              style={{ backgroundColor: MATERIAL_COLORS[material] }}
              aria-hidden="true"
            />
            <span className="material-picker__label">
              {MATERIAL_LABELS[material]}
            </span>
            {loading === material && (
              <span className="material-picker__spinner" aria-label="Applying material..." />
            )}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * Extracts alternative material suggestions from an error response.
 * Returns at least 2 alternatives different from the requested material.
 * Validates: Requirement 2.4
 */
function extractAlternatives(
  suggestion: string | undefined,
  requestedMaterial: MaterialType
): MaterialType[] {
  const allMaterials = Object.values(MaterialTypeEnum);
  const alternatives = allMaterials.filter((m) => m !== requestedMaterial);

  // If server provides specific alternatives in suggestion text, parse them
  if (suggestion) {
    const mentioned = allMaterials.filter(
      (m) => m !== requestedMaterial && suggestion.toLowerCase().includes(m.replace("_", " "))
    );
    if (mentioned.length >= 2) return mentioned;
  }

  // Fallback: return first 2 alternatives from the list
  return alternatives.slice(0, 2);
}

export default MaterialPicker;
