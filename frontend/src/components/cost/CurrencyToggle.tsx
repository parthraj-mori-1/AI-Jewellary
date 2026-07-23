import { Currency } from "../../types";
import type { Currency as CurrencyValue } from "../../types";
import "./CurrencyToggle.css";

interface CurrencyToggleProps {
  value: CurrencyValue;
  onChange: (currency: CurrencyValue) => void;
  disabled?: boolean;
}

/**
 * A simple toggle button for switching between INR and USD currencies.
 */
export default function CurrencyToggle({
  value,
  onChange,
  disabled = false,
}: CurrencyToggleProps) {
  return (
    <div className="currency-toggle" role="group" aria-label="Currency selection">
      <button
        type="button"
        className={`currency-toggle__btn ${
          value === Currency.INR ? "currency-toggle__btn--active" : ""
        }`}
        onClick={() => onChange(Currency.INR)}
        disabled={disabled}
        aria-pressed={value === Currency.INR}
      >
        ₹ INR
      </button>
      <button
        type="button"
        className={`currency-toggle__btn ${
          value === Currency.USD ? "currency-toggle__btn--active" : ""
        }`}
        onClick={() => onChange(Currency.USD)}
        disabled={disabled}
        aria-pressed={value === Currency.USD}
      >
        $ USD
      </button>
    </div>
  );
}
