import type {
  CostEstimate as CostEstimateType,
  Currency,
} from "../../types";
import "./CostEstimate.css";

interface CostEstimateProps {
  resources: CostEstimateType[];
  totalEstimatedCost: number;
  currency: Currency;
  pricesLastUpdated: string;
  pricesAreCurrent: boolean;
}

/**
 * Displays a table of identified resources with price per unit,
 * quantity, and subtotal. Shows a staleness warning banner when
 * prices are not current.
 */
export default function CostEstimate({
  resources,
  totalEstimatedCost,
  currency,
  pricesLastUpdated,
  pricesAreCurrent,
}: CostEstimateProps) {
  function formatCurrency(amount: number): string {
    if (currency === "INR") {
      return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return `$${amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function formatTimestamp(isoString: string): string {
    const date = new Date(isoString);
    return date.toLocaleString();
  }

  return (
    <div className="cost-estimate">
      <h3 className="cost-estimate__title">Cost Estimation</h3>

      {!pricesAreCurrent && (
        <div
          className="cost-estimate__stale-warning"
          role="alert"
          aria-live="polite"
        >
          <span className="cost-estimate__stale-icon" aria-hidden="true">
            ⚠️
          </span>
          <span>
            Prices may not be current. Last updated:{" "}
            {formatTimestamp(pricesLastUpdated)}
          </span>
        </div>
      )}

      {resources.length === 0 ? (
        <p className="cost-estimate__empty">No cost data available.</p>
      ) : (
        <>
          <div className="cost-estimate__table-wrapper">
            <table className="cost-estimate__table">
              <thead>
                <tr>
                  <th>Resource</th>
                  <th>Type</th>
                  <th>Quantity</th>
                  <th>Price / Unit</th>
                  <th>Subtotal</th>
                </tr>
              </thead>
              <tbody>
                {resources.map((resource, index) => (
                  <tr
                    key={`${resource.resource_name}-${index}`}
                    className={
                      !resource.price_available
                        ? "cost-estimate__row--unavailable"
                        : ""
                    }
                  >
                    <td>{resource.resource_name}</td>
                    <td className="cost-estimate__type-cell">
                      {resource.resource_type}
                    </td>
                    <td>
                      {resource.quantity.toFixed(2)} {resource.unit}
                    </td>
                    <td>
                      {resource.price_available
                        ? `${formatCurrency(resource.price_per_unit)}/${resource.unit}`
                        : "Unavailable"}
                    </td>
                    <td>
                      {resource.price_available
                        ? formatCurrency(resource.subtotal)
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="cost-estimate__total">
            <span className="cost-estimate__total-label">
              Total Estimated Cost
            </span>
            <span className="cost-estimate__total-value">
              {formatCurrency(totalEstimatedCost)}
            </span>
          </div>
        </>
      )}
    </div>
  );
}
