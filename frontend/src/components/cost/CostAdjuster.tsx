import { useState } from "react";
import type { IdentifiedResource } from "../../types";
import "./CostAdjuster.css";

interface CostAdjusterProps {
  resources: IdentifiedResource[];
  onAdjust: (resourceName: string, newQuantity: number) => void;
}

/**
 * Provides range sliders for adjusting weight (grams) or carats
 * for each identified resource, triggering cost recalculation.
 */
export default function CostAdjuster({
  resources,
  onAdjust,
}: CostAdjusterProps) {
  // Track local slider values for each resource
  const [values, setValues] = useState<Record<string, number>>(() => {
    const initial: Record<string, number> = {};
    for (const resource of resources) {
      if (resource.type === "metal" && resource.estimated_weight_grams) {
        // Default to midpoint of estimated range
        const [min, max] = resource.estimated_weight_grams;
        initial[resource.name] = (min + max) / 2;
      } else if (
        (resource.type === "gemstone" || resource.type === "diamond") &&
        resource.estimated_carat
      ) {
        const [min, max] = resource.estimated_carat;
        initial[resource.name] = (min + max) / 2;
      }
    }
    return initial;
  });

  function getRange(resource: IdentifiedResource): {
    min: number;
    max: number;
    step: number;
    unit: string;
  } {
    if (resource.type === "metal" && resource.estimated_weight_grams) {
      const [min, max] = resource.estimated_weight_grams;
      // Allow ±50% beyond estimated range for user flexibility
      const rangeMin = Math.max(0, min * 0.5);
      const rangeMax = max * 1.5;
      return { min: rangeMin, max: rangeMax, step: 0.1, unit: "g" };
    }
    if (
      (resource.type === "gemstone" || resource.type === "diamond") &&
      resource.estimated_carat
    ) {
      const [min, max] = resource.estimated_carat;
      const rangeMin = Math.max(0, min * 0.5);
      const rangeMax = max * 1.5;
      return { min: rangeMin, max: rangeMax, step: 0.01, unit: "ct" };
    }
    return { min: 0, max: 100, step: 0.1, unit: "" };
  }

  function handleSliderChange(resourceName: string, newValue: number) {
    setValues((prev) => ({ ...prev, [resourceName]: newValue }));
    onAdjust(resourceName, newValue);
  }

  const adjustableResources = resources.filter(
    (r) =>
      (r.type === "metal" && r.estimated_weight_grams) ||
      ((r.type === "gemstone" || r.type === "diamond") && r.estimated_carat)
  );

  if (adjustableResources.length === 0) {
    return null;
  }

  return (
    <div className="cost-adjuster">
      <h4 className="cost-adjuster__title">Adjust Quantities</h4>
      <div className="cost-adjuster__list">
        {adjustableResources.map((resource) => {
          const range = getRange(resource);
          const currentValue = values[resource.name] ?? range.min;
          return (
            <div key={resource.name} className="cost-adjuster__item">
              <div className="cost-adjuster__item-header">
                <span className="cost-adjuster__item-name">
                  {resource.name}
                </span>
                <span className="cost-adjuster__item-value">
                  {currentValue.toFixed(2)} {range.unit}
                </span>
              </div>
              <input
                type="range"
                className="cost-adjuster__slider"
                min={range.min}
                max={range.max}
                step={range.step}
                value={currentValue}
                onChange={(e) =>
                  handleSliderChange(resource.name, parseFloat(e.target.value))
                }
                aria-label={`Adjust ${resource.name} quantity`}
              />
              <div className="cost-adjuster__range-labels">
                <span>
                  {range.min.toFixed(2)} {range.unit}
                </span>
                <span>
                  {range.max.toFixed(2)} {range.unit}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
