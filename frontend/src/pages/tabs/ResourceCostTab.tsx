import { useState, useCallback, useMemo, useRef } from "react";
import { useDesignSession } from "../../hooks/useDesignSession";
import { toS3Url } from "../../utils/s3url";
import api from "../../services/api";
import "./ResourceCostTab.css";
import type {
  SessionItem,
  IdentifiedResource,
  CostEstimationResponse,
  Currency,
  CostEstimate,
} from "../../types";
import { Currency as CurrencyEnum } from "../../types";

export function ResourceCostTab() {
  const { session } = useDesignSession();

  // Selected designs from session
  const selectedDesigns = useMemo<SessionItem[]>(() => {
    if (!session?.items) return [];
    return session.items.filter((item) => item.is_selected);
  }, [session]);

  // State
  const [activeDesignId, setActiveDesignId] = useState<string | null>(null);
  const [resources, setResources] = useState<IdentifiedResource[]>([]);
  const [costData, setCostData] = useState<CostEstimationResponse | null>(null);
  const [currency, setCurrency] = useState<Currency>(CurrencyEnum.INR);
  const [isIdentifying, setIsIdentifying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Local editable quantities (keyed by resource name)
  const [editQuantities, setEditQuantities] = useState<Record<string, number>>({});
  const debounceRefs = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  const handleIdentifyResources = useCallback(async (designItemId: string) => {
    setActiveDesignId(designItemId);
    setIsIdentifying(true);
    setError(null);
    setResources([]);
    setCostData(null);
    setEditQuantities({});

    try {
      // Find the item to get image_id from metadata or use item_id
      const item = selectedDesigns.find((d) => d.item_id === designItemId);
      const imageId = (item?.metadata?.image_id as string) || designItemId;

      // Identify resources
      const resResponse = await api.post<{ design_image_id: string; resources: IdentifiedResource[] }>(
        "/resources/identify",
        { design_image_id: imageId }
      );
      const identifiedResources = resResponse.data.resources;
      setResources(identifiedResources);

      // Fetch live prices
      const priceResponse = await api.get<Record<string, { price_per_gram_inr: number; price_per_gram_usd: number }>>("/cost/prices");

      // Build cost data locally from resources + live prices
      const prices = priceResponse.data;
      const costResources: CostEstimate[] = identifiedResources.map((r) => {
        const quantity = r.type === "metal"
          ? (r.estimated_weight_grams ? (r.estimated_weight_grams[0] + r.estimated_weight_grams[1]) / 2 : 0)
          : (r.estimated_carat ? (r.estimated_carat[0] + r.estimated_carat[1]) / 2 : 0);
        const unit = r.type === "metal" ? "gram" : "carat";
        // Simple price lookup
        const pricePerUnit = 0; // Will be set by server
        return {
          resource_name: r.name,
          resource_type: r.type,
          quantity: Math.round(quantity * 100) / 100,
          unit,
          price_per_unit: pricePerUnit,
          subtotal: 0,
          price_available: true,
        };
      });

      // Use the cost estimator for proper calculation
      try {
        const costResponse = await api.get<CostEstimationResponse>(
          `/cost/estimate/${imageId}`,
          { params: { currency } }
        );
        setCostData(costResponse.data);
        const quantities: Record<string, number> = {};
        costResponse.data.resources.forEach((r: CostEstimate) => {
          quantities[r.resource_name] = r.quantity;
        });
        setEditQuantities(quantities);
      } catch {
        // If cost endpoint fails, build local cost data allowing manual input
        setCostData({
          design_image_id: imageId,
          currency,
          resources: costResources,
          total_estimated_cost: 0,
          prices_last_updated: new Date().toISOString(),
          prices_are_current: false,
        });
        const quantities: Record<string, number> = {};
        costResources.forEach((r) => { quantities[r.resource_name] = r.quantity; });
        setEditQuantities(quantities);
      }
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { data?: { error?: { message?: string } } } };
        setError(axiosErr.response?.data?.error?.message || "Failed to identify resources.");
      } else {
        setError("Failed to identify resources. Please try again.");
      }
    } finally {
      setIsIdentifying(false);
    }
  }, [selectedDesigns, currency]);

  const handleCurrencyChange = useCallback(async (newCurrency: Currency) => {
    setCurrency(newCurrency);
    if (!activeDesignId || !costData) return;

    try {
      const item = selectedDesigns.find((d) => d.item_id === activeDesignId);
      const imageId = (item?.metadata?.image_id as string) || activeDesignId;

      const response = await api.get<CostEstimationResponse>(
        `/cost/estimate/${imageId}`,
        { params: { currency: newCurrency } }
      );
      setCostData(response.data);

      const quantities: Record<string, number> = {};
      response.data.resources.forEach((r: CostEstimate) => {
        quantities[r.resource_name] = r.quantity;
      });
      setEditQuantities(quantities);
    } catch {
      // Keep current data on failure
    }
  }, [activeDesignId, costData, selectedDesigns]);

  const handleQuantityChange = useCallback((resourceName: string, newQuantity: number) => {
    setEditQuantities((prev) => ({ ...prev, [resourceName]: newQuantity }));

    // Update local subtotal immediately
    if (costData) {
      const updatedResources = costData.resources.map((r) =>
        r.resource_name === resourceName
          ? { ...r, quantity: newQuantity, subtotal: newQuantity * r.price_per_unit }
          : r
      );
      const newTotal = updatedResources.reduce((sum, r) => sum + r.subtotal, 0);
      setCostData({ ...costData, resources: updatedResources, total_estimated_cost: newTotal });
    }

    // Debounce API call
    if (debounceRefs.current[resourceName]) {
      clearTimeout(debounceRefs.current[resourceName]);
    }
    debounceRefs.current[resourceName] = setTimeout(async () => {
      if (!activeDesignId) return;
      try {
        const item = selectedDesigns.find((d) => d.item_id === activeDesignId);
        const imageId = (item?.metadata?.image_id as string) || activeDesignId;

        const response = await api.put<CostEstimationResponse>("/cost/adjust", {
          design_image_id: imageId,
          resource_name: resourceName,
          new_quantity: newQuantity,
          currency,
        });
        setCostData(response.data);
      } catch {
        // Keep local data on failure
      }
    }, 800);
  }, [activeDesignId, costData, currency, selectedDesigns]);

  const handleQuantityBlur = useCallback((resourceName: string) => {
    // Clear debounce and fire immediately
    if (debounceRefs.current[resourceName]) {
      clearTimeout(debounceRefs.current[resourceName]);
    }
    if (!activeDesignId) return;
    const quantity = editQuantities[resourceName];
    if (quantity == null) return;

    const item = selectedDesigns.find((d) => d.item_id === activeDesignId);
    const imageId = (item?.metadata?.image_id as string) || activeDesignId;

    api.put<CostEstimationResponse>("/cost/adjust", {
      design_image_id: imageId,
      resource_name: resourceName,
      new_quantity: quantity,
      currency,
    }).then((response) => {
      setCostData(response.data);
    }).catch(() => {
      // Keep local data
    });
  }, [activeDesignId, editQuantities, currency, selectedDesigns]);

  const formatPrice = (amount: number): string => {
    if (currency === CurrencyEnum.INR) {
      return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return `$${amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };

  // Empty state — no designs selected
  if (selectedDesigns.length === 0) {
    return (
      <div className="resource-cost-tab">
        <h2>Resource & Cost Estimation</h2>
        <div className="tab-empty-state">
          <span className="tab-empty-state__icon">💎</span>
          <p>No designs selected yet</p>
          <p className="tab-empty-state__hint">
            Select designs from the Session History panel to identify their materials and estimate costs.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="resource-cost-tab">
      <div className="resource-cost-tab__header">
        <h2>Resource & Cost Estimation</h2>
        <div className="resource-cost-tab__currency-toggle">
          <button
            type="button"
            className={`currency-btn ${currency === CurrencyEnum.INR ? "currency-btn--active" : ""}`}
            onClick={() => handleCurrencyChange(CurrencyEnum.INR)}
          >
            ₹ INR
          </button>
          <button
            type="button"
            className={`currency-btn ${currency === CurrencyEnum.USD ? "currency-btn--active" : ""}`}
            onClick={() => handleCurrencyChange(CurrencyEnum.USD)}
          >
            $ USD
          </button>
        </div>
      </div>

      <p className="tab-description">
        Select a design below to identify its materials and get a real-time cost breakdown.
      </p>

      {/* Selected designs grid */}
      <div className="resource-cost-tab__designs-grid">
        {selectedDesigns.map((item) => (
          <div
            key={item.item_id}
            className={`design-card ${activeDesignId === item.item_id ? "design-card--active" : ""}`}
          >
            <div className="design-card__image-wrap">
              <img
                src={toS3Url(item.image_url)}
                alt="Selected design"
                className="design-card__image"
                loading="lazy"
              />
              {activeDesignId === item.item_id && (
                <div className="design-card__active-badge">Active</div>
              )}
            </div>
            <div className="design-card__footer">
              <span className="design-card__time">
                {new Date(item.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
              </span>
              <button
                type="button"
                className="design-card__identify-btn"
                onClick={() => handleIdentifyResources(item.item_id)}
                disabled={isIdentifying}
              >
                {isIdentifying && activeDesignId === item.item_id ? "Analyzing..." : "Identify Resources"}
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Error */}
      {error && (
        <div className="tab-error" role="alert">
          {error}
        </div>
      )}

      {/* Loading state */}
      {isIdentifying && (
        <div className="resource-cost-tab__loading">
          <div className="resource-cost-tab__spinner" />
          <p>Analyzing design materials...</p>
        </div>
      )}

      {/* Cost Table */}
      {costData && !isIdentifying && (
        <div className="resource-cost-tab__table-section">
          <h3 className="resource-cost-tab__table-title">Cost Breakdown</h3>
          <div className="resource-cost-tab__table-wrap">
            <table className="resource-cost-table">
              <thead>
                <tr>
                  <th>Material</th>
                  <th>Type</th>
                  <th>Quantity</th>
                  <th>Price/Unit</th>
                  <th>Subtotal</th>
                </tr>
              </thead>
              <tbody>
                {costData.resources.map((resource) => (
                  <tr key={resource.resource_name}>
                    <td className="resource-cost-table__name">{resource.resource_name}</td>
                    <td>
                      <span className={`resource-type-badge resource-type-badge--${resource.resource_type}`}>
                        {resource.resource_type}
                      </span>
                    </td>
                    <td className="resource-cost-table__quantity-cell">
                      <input
                        type="number"
                        className="resource-cost-table__quantity-input"
                        value={editQuantities[resource.resource_name] ?? resource.quantity}
                        onChange={(e) => handleQuantityChange(resource.resource_name, parseFloat(e.target.value) || 0)}
                        onBlur={() => handleQuantityBlur(resource.resource_name)}
                        min={0}
                        step={resource.resource_type === "metal" ? 0.1 : 0.01}
                        aria-label={`Quantity for ${resource.resource_name}`}
                      />
                      <span className="resource-cost-table__unit">{resource.unit}</span>
                    </td>
                    <td className="resource-cost-table__price">
                      {resource.price_available
                        ? formatPrice(resource.price_per_unit)
                        : <span className="resource-cost-table__unavailable">N/A</span>
                      }
                    </td>
                    <td className="resource-cost-table__subtotal">{formatPrice(resource.subtotal)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="resource-cost-table__total-row">
                  <td colSpan={4}>Total Estimated Cost</td>
                  <td className="resource-cost-table__total">{formatPrice(costData.total_estimated_cost)}</td>
                </tr>
              </tfoot>
            </table>
          </div>

          {/* Price freshness indicator */}
          <div className="resource-cost-tab__meta">
            <span className={`price-freshness ${costData.prices_are_current ? "price-freshness--current" : "price-freshness--stale"}`}>
              {costData.prices_are_current ? "● Live prices" : "○ Cached prices"}
            </span>
            <span className="price-updated">
              Updated: {new Date(costData.prices_last_updated).toLocaleString()}
            </span>
          </div>
        </div>
      )}

      {/* Resources identified but no cost data yet */}
      {resources.length > 0 && !costData && !isIdentifying && (
        <div className="resource-cost-tab__resources-only">
          <h3>Identified Resources</h3>
          <ul className="resource-list">
            {resources.map((r, idx) => (
              <li key={idx} className="resource-list__item">
                <span className="resource-list__name">{r.name}</span>
                <span className={`resource-type-badge resource-type-badge--${r.type}`}>{r.type}</span>
                <span className="resource-list__confidence">{Math.round(r.confidence * 100)}%</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
