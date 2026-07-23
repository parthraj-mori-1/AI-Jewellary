import { useState } from "react";
import { ResourceType } from "../../types";
import type { ResourceType as ResourceTypeValue } from "../../types";
import "./ManualResourceInput.css";

interface ManualResourceInputProps {
  onSubmit: (name: string, type: ResourceTypeValue) => void;
  onCancel: () => void;
}

const RESOURCE_TYPE_OPTIONS: { value: ResourceTypeValue; label: string }[] = [
  { value: ResourceType.METAL, label: "Metal" },
  { value: ResourceType.GEMSTONE, label: "Gemstone" },
  { value: ResourceType.DIAMOND, label: "Diamond" },
];

/**
 * A form modal for manually specifying an unidentified resource's
 * type and name from a predefined list.
 */
export default function ManualResourceInput({
  onSubmit,
  onCancel,
}: ManualResourceInputProps) {
  const [name, setName] = useState("");
  const [type, setType] = useState<ResourceTypeValue>(ResourceType.METAL);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) return;
    onSubmit(trimmedName, type);
  }

  return (
    <div className="manual-resource-overlay" onClick={onCancel}>
      <div
        className="manual-resource-modal"
        role="dialog"
        aria-label="Specify resource manually"
        onClick={(e) => e.stopPropagation()}
      >
        <h4 className="manual-resource-modal__title">
          Specify Resource Manually
        </h4>
        <form onSubmit={handleSubmit} className="manual-resource-form">
          <div className="manual-resource-form__field">
            <label htmlFor="resource-name">Resource Name</label>
            <input
              id="resource-name"
              type="text"
              placeholder="e.g., Ruby, Yellow Gold, Diamond"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              autoFocus
            />
          </div>

          <div className="manual-resource-form__field">
            <label htmlFor="resource-type">Resource Type</label>
            <select
              id="resource-type"
              value={type}
              onChange={(e) => setType(e.target.value as ResourceTypeValue)}
            >
              {RESOURCE_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="manual-resource-form__actions">
            <button
              type="button"
              className="manual-resource-form__cancel-btn"
              onClick={onCancel}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="manual-resource-form__submit-btn"
              disabled={!name.trim()}
            >
              Confirm
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
