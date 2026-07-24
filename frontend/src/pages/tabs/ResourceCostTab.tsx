import { useState, useCallback, useMemo, useEffect } from "react";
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
  const { session, refresh } = useDesignSession();

  // Refresh session when tab becomes visible
  useEffect(() => { refresh(); }, []);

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
  const [editPrices, setEditPrices] = useState<Record<string, number>>({});

  // Additional cost components (jewelry industry standard)
  const [makingChargesPercent, setMakingChargesPercent] = useState<number>(12);
  const [otherCharges, setOtherCharges] = useState<number>(500);
  const [gstPercent, setGstPercent] = useState<number>(3);
  const [finalPriceBreakdown, setFinalPriceBreakdown] = useState<{
    metalValue: number;
    stoneCost: number;
    makingCharges: number;
    otherCharges: number;
    subtotal: number;
    gst: number;
    finalPrice: number;
  } | null>(null);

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
      await api.get<Record<string, { price_per_gram_inr: number; price_per_gram_usd: number }>>("/cost/prices");

      // Build cost data locally from resources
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
      const price = editPrices[resourceName] ?? costData.resources.find(r => r.resource_name === resourceName)?.price_per_unit ?? 0;
      const updatedResources = costData.resources.map((r) =>
        r.resource_name === resourceName
          ? { ...r, quantity: newQuantity, subtotal: newQuantity * price }
          : r
      );
      const newTotal = updatedResources.reduce((sum, r) => sum + (r.price_available ? r.subtotal : 0), 0);
      setCostData({ ...costData, resources: updatedResources, total_estimated_cost: newTotal });
    }
  }, [costData, editPrices]);

  const handlePriceChange = useCallback((resourceName: string, newPrice: number) => {
    setEditPrices((prev) => ({ ...prev, [resourceName]: newPrice }));

    // Update local subtotal immediately
    if (costData) {
      const quantity = editQuantities[resourceName] ?? costData.resources.find(r => r.resource_name === resourceName)?.quantity ?? 0;
      const updatedResources = costData.resources.map((r) =>
        r.resource_name === resourceName
          ? { ...r, price_per_unit: newPrice, subtotal: quantity * newPrice, price_available: true }
          : r
      );
      const newTotal = updatedResources.reduce((sum, r) => sum + (r.price_available ? r.subtotal : 0), 0);
      setCostData({ ...costData, resources: updatedResources, total_estimated_cost: newTotal });
    }
  }, [costData, editQuantities]);

  const handleAddMaterial = useCallback(() => {
    if (!costData) return;
    const name = prompt("Enter material name (e.g., Ruby, White Gold, Emerald):");
    if (!name?.trim()) return;

    const type = prompt("Enter type: metal, gemstone, or diamond") || "metal";
    const unit = type === "metal" ? "gram" : "carat";

    const newResource: CostEstimate = {
      resource_name: name.trim(),
      resource_type: type as "metal" | "gemstone" | "diamond",
      quantity: 1,
      unit,
      price_per_unit: 0,
      subtotal: 0,
      price_available: true,
    };

    const updatedResources = [...costData.resources, newResource];
    setCostData({ ...costData, resources: updatedResources });
    setEditQuantities((prev) => ({ ...prev, [name.trim()]: 1 }));
    setEditPrices((prev) => ({ ...prev, [name.trim()]: 0 }));
  }, [costData]);

  const handleRecalculate = useCallback(() => {
    if (!costData) return;

    // Calculate metal value (sum of metal subtotals)
    const metalValue = costData.resources
      .filter((r) => r.resource_type === "metal")
      .reduce((sum, r) => sum + r.subtotal, 0);

    // Calculate stone cost (sum of gemstone + diamond subtotals)
    const stoneCost = costData.resources
      .filter((r) => r.resource_type === "gemstone" || r.resource_type === "diamond")
      .reduce((sum, r) => sum + r.subtotal, 0);

    // Making charges (% of metal value)
    const makingCharges = metalValue * (makingChargesPercent / 100);

    // Subtotal before tax
    const subtotal = metalValue + stoneCost + makingCharges + otherCharges;

    // GST
    const gst = subtotal * (gstPercent / 100);

    // Final price
    const finalPrice = subtotal + gst;

    setFinalPriceBreakdown({
      metalValue: Math.round(metalValue * 100) / 100,
      stoneCost: Math.round(stoneCost * 100) / 100,
      makingCharges: Math.round(makingCharges * 100) / 100,
      otherCharges,
      subtotal: Math.round(subtotal * 100) / 100,
      gst: Math.round(gst * 100) / 100,
      finalPrice: Math.round(finalPrice * 100) / 100,
    });
  }, [costData, makingChargesPercent, otherCharges, gstPercent]);

  const handleQuantityBlur = useCallback((_resourceName: string) => {
    // No-op: calculations are done locally on change
  }, []);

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
        <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
          <button
            type="button"
            className="session-card__btn session-card__btn--select"
            onClick={() => refresh()}
            style={{ padding: "6px 12px", fontSize: "12px" }}
          >
            ↻ Refresh
          </button>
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
                      <input
                        type="number"
                        className="resource-cost-table__quantity-input"
                        value={editPrices[resource.resource_name] ?? resource.price_per_unit}
                        onChange={(e) => handlePriceChange(resource.resource_name, parseFloat(e.target.value) || 0)}
                        min={0}
                        step={0.01}
                        aria-label={`Price per unit for ${resource.resource_name}`}
                      />
                    </td>
                    <td className="resource-cost-table__subtotal">{formatPrice(resource.subtotal)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="resource-cost-table__total-row">
                  <td colSpan={4}>Materials Subtotal</td>
                  <td className="resource-cost-table__total">{formatPrice(costData.total_estimated_cost)}</td>
                </tr>
              </tfoot>
            </table>
          </div>

          {/* Add Material button */}
          <button
            type="button"
            className="resource-cost-tab__add-btn"
            onClick={handleAddMaterial}
          >
            + Add Material
          </button>

          {/* Full Pricing Breakdown Section */}
          <div className="pricing-breakdown">
            <h3 className="pricing-breakdown__title">Final Price Calculation</h3>
            <p className="pricing-breakdown__formula">
              Final Price = Metal Value + Making Charges + Stone Cost + Other Charges + GST
            </p>

            <div className="pricing-breakdown__inputs">
              <div className="pricing-breakdown__field">
                <label>Making Charges (%)</label>
                <input
                  type="number"
                  value={makingChargesPercent}
                  onChange={(e) => setMakingChargesPercent(parseFloat(e.target.value) || 0)}
                  min={0}
                  max={100}
                  step={0.5}
                />
                <span className="pricing-breakdown__hint">% of metal value</span>
              </div>

              <div className="pricing-breakdown__field">
                <label>Other Charges ({currency === "INR" ? "₹" : "$"})</label>
                <input
                  type="number"
                  value={otherCharges}
                  onChange={(e) => setOtherCharges(parseFloat(e.target.value) || 0)}
                  min={0}
                  step={100}
                />
                <span className="pricing-breakdown__hint">Hallmarking, packaging, etc.</span>
              </div>

              <div className="pricing-breakdown__field">
                <label>GST (%)</label>
                <input
                  type="number"
                  value={gstPercent}
                  onChange={(e) => setGstPercent(parseFloat(e.target.value) || 0)}
                  min={0}
                  max={28}
                  step={0.5}
                />
                <span className="pricing-breakdown__hint">3% on gold/silver in India</span>
              </div>
            </div>

            <button
              type="button"
              className="pricing-breakdown__recalculate"
              onClick={handleRecalculate}
            >
              Recalculate Final Price
            </button>

            {finalPriceBreakdown && (
              <div className="pricing-breakdown__result">
                <table className="pricing-breakdown__table">
                  <tbody>
                    <tr>
                      <td>Metal Value</td>
                      <td>{formatPrice(finalPriceBreakdown.metalValue)}</td>
                    </tr>
                    <tr>
                      <td>Making Charges ({makingChargesPercent}%)</td>
                      <td>{formatPrice(finalPriceBreakdown.makingCharges)}</td>
                    </tr>
                    <tr>
                      <td>Stone Cost</td>
                      <td>{formatPrice(finalPriceBreakdown.stoneCost)}</td>
                    </tr>
                    <tr>
                      <td>Other Charges</td>
                      <td>{formatPrice(finalPriceBreakdown.otherCharges)}</td>
                    </tr>
                    <tr className="pricing-breakdown__subtotal-row">
                      <td>Subtotal</td>
                      <td>{formatPrice(finalPriceBreakdown.subtotal)}</td>
                    </tr>
                    <tr>
                      <td>GST ({gstPercent}%)</td>
                      <td>{formatPrice(finalPriceBreakdown.gst)}</td>
                    </tr>
                    <tr className="pricing-breakdown__final-row">
                      <td>Final Price</td>
                      <td>{formatPrice(finalPriceBreakdown.finalPrice)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            )}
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
