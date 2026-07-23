import { type AccessoryType, AccessoryType as AT } from "../../types";
import "./AccessoryTypeSelector.css";

interface AccessoryTypeSelectorProps {
  selected: AccessoryType[];
  onChange: (selected: AccessoryType[]) => void;
  disabled?: boolean;
}

const ACCESSORY_OPTIONS: { value: AccessoryType; label: string }[] = [
  { value: AT.RING, label: "Ring" },
  { value: AT.NOSE_RING, label: "Nose Ring" },
  { value: AT.EAR_BALI, label: "Ear Bali" },
  { value: AT.BANGLE, label: "Bangle" },
  { value: AT.NECKLACE, label: "Necklace" },
  { value: AT.PENDANT, label: "Pendant" },
  { value: AT.EARRING, label: "Earring" },
];

export default function AccessoryTypeSelector({
  selected,
  onChange,
  disabled = false,
}: AccessoryTypeSelectorProps) {
  const handleToggle = (type: AccessoryType) => {
    if (disabled) return;
    if (selected.includes(type)) {
      onChange(selected.filter((t) => t !== type));
    } else {
      onChange([...selected, type]);
    }
  };

  return (
    <fieldset className="accessory-type-selector" disabled={disabled}>
      <legend className="accessory-type-selector__legend">
        Select accessory types to match
      </legend>
      <div className="accessory-type-selector__grid">
        {ACCESSORY_OPTIONS.map((option) => {
          const isChecked = selected.includes(option.value);
          return (
            <label
              key={option.value}
              className={`accessory-type-selector__option ${isChecked ? "accessory-type-selector__option--selected" : ""}`}
            >
              <input
                type="checkbox"
                checked={isChecked}
                onChange={() => handleToggle(option.value)}
                disabled={disabled}
                aria-label={`Match ${option.label}`}
              />
              <span className="accessory-type-selector__label">
                {option.label}
              </span>
            </label>
          );
        })}
      </div>
      {selected.length === 0 && (
        <p className="accessory-type-selector__hint">
          Select at least one accessory type to generate matches.
        </p>
      )}
    </fieldset>
  );
}
