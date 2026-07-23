import { AccessoryMatchForm } from "../../components/accessory";
import type { DesignImage } from "../../types";

interface SessionDesign {
  image_id: string;
  url: string;
  thumbnail_url: string;
}

interface AccessoryTabProps {
  selectedDesign: DesignImage | null;
  sessionDesigns: SessionDesign[];
  onDesignSelect: (design: DesignImage) => void;
}

export function AccessoryTab({ selectedDesign: _, sessionDesigns, onDesignSelect }: AccessoryTabProps) {
  return (
    <div className="accessory-tab">
      <h2>Accessory Matching</h2>
      <p className="tab-description">
        Generate matching accessories based on an existing jewelry piece, uploaded image, or sample from the gallery.
      </p>

      <AccessoryMatchForm
        sessionDesigns={sessionDesigns}
        onSelectDesign={onDesignSelect}
      />
    </div>
  );
}
