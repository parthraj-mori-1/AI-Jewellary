import { useState, useCallback } from "react";
import { MaterialPicker, MaterialPreview } from "../../components/material";
import type { DesignImage, MaterialChangeResponse, MaterialType } from "../../types";
import type { VersionHistoryEntry } from "../../components/material/MaterialPreview";

interface MaterialTabProps {
  selectedDesign: DesignImage | null;
  onRefreshSession: () => Promise<void>;
}

export function MaterialTab({ selectedDesign, onRefreshSession }: MaterialTabProps) {
  const [currentMaterial, setCurrentMaterial] = useState<MaterialType | undefined>(undefined);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [versionHistory, setVersionHistory] = useState<VersionHistoryEntry[]>([]);
  // Track all image URLs by ID for version history thumbnails
  const [imageUrlMap, setImageUrlMap] = useState<Record<string, string>>({});

  const handleMaterialChange = useCallback(
    async (response: MaterialChangeResponse) => {
      setCurrentMaterial(response.material_applied);
      setPreviewUrl(response.new_image_url);

      // Update the URL map with the new image
      setImageUrlMap((prev) => {
        const updated = { ...prev, [response.new_image_id]: response.new_image_url };
        // Also store original if we have it
        if (selectedDesign) {
          updated[response.original_image_id] = selectedDesign.url;
        }
        return updated;
      });

      // Build version history entries using our URL map
      setImageUrlMap((prevMap) => {
        const updatedMap = {
          ...prevMap,
          [response.new_image_id]: response.new_image_url,
        };
        if (selectedDesign) {
          updatedMap[response.original_image_id] = selectedDesign.url;
        }

        const entries: VersionHistoryEntry[] = response.version_history.map((id, index) => ({
          imageId: id,
          imageUrl: updatedMap[id] || selectedDesign?.url || "",
          material: index === response.version_history.length - 1
            ? response.material_applied
            : ("yellow_gold" as MaterialType),
        }));
        setVersionHistory(entries);

        return updatedMap;
      });

      await onRefreshSession();
    },
    [onRefreshSession, selectedDesign]
  );

  if (!selectedDesign) {
    return (
      <div className="material-tab">
        <h2>Material Customization</h2>
        <p className="tab-empty-state">
          Please select a design from the Design Generation tab first.
        </p>
      </div>
    );
  }

  return (
    <div className="material-tab">
      <h2>Material Customization</h2>
      <p className="tab-description">
        Change the material of your selected design to see how it looks in different metals.
      </p>

      <MaterialPicker
        designImageId={selectedDesign.image_id}
        selectedMaterial={currentMaterial}
        onMaterialChange={handleMaterialChange}
      />

      <MaterialPreview
        originalImageUrl={selectedDesign.url}
        currentImageUrl={previewUrl || undefined}
        currentMaterial={currentMaterial}
        versionHistory={versionHistory}
        onRevert={(entry: VersionHistoryEntry) => {
          setPreviewUrl(entry.imageUrl || selectedDesign.url);
          setCurrentMaterial(entry.material);
        }}
      />
    </div>
  );
}
