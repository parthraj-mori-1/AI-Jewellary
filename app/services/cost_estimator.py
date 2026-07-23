"""Cost estimator service for calculating material costs with live pricing."""

import logging
from datetime import datetime, timezone
from typing import Optional

from app.config.settings import Settings
from app.models.cost import CostEstimate, CostEstimationResponse
from app.models.enums import Currency, ResourceType
from app.models.resource import IdentifiedResource
from app.services.price_service import PriceService

logger = logging.getLogger(__name__)

# Default exchange rate used when spot prices are unavailable for derivation
DEFAULT_USD_INR_RATE = 83.0

# Gem prices per carat in INR (not available from metals spot APIs)
GEM_PRICE_PER_CARAT_INR: dict[str, float] = {
    "diamond": 350000.0,
    "ruby": 150000.0,
    "emerald": 120000.0,
    "sapphire": 100000.0,
    "tanzanite": 80000.0,
    "opal": 30000.0,
    "amethyst": 5000.0,
    "topaz": 8000.0,
    "garnet": 4000.0,
    "pearl": 10000.0,
}

# Mapping from resource names to price service material keys
METAL_NAME_TO_PRICE_KEY: dict[str, str] = {
    "yellow gold": "gold_24k",
    "gold": "gold_24k",
    "gold 24k": "gold_24k",
    "gold 22k": "gold_22k",
    "gold 18k": "gold_18k",
    "white gold": "gold_18k",
    "rose gold": "gold_18k",
    "silver": "silver",
    "platinum": "platinum",
}


class CostEstimatorService:
    """Service for estimating material costs of jewelry designs.

    Fetches live spot prices via PriceService and calculates total
    estimated costs based on identified resources. Supports user-adjustable
    quantity and INR/USD currency toggle.
    """

    def __init__(self, price_service: PriceService = None, settings: Settings = None):
        """Initialize CostEstimatorService.

        Args:
            price_service: PriceService instance for fetching spot prices.
                If None, creates one from settings.
            settings: Application settings. Required if price_service is None.
        """
        if price_service is not None:
            self._price_service = price_service
        else:
            from app.config.settings import get_settings
            settings = settings or get_settings()
            self._price_service = PriceService(settings)

        self._settings = settings
        # Internal cache: design_image_id -> list[IdentifiedResource]
        self._resource_cache: dict[str, list[IdentifiedResource]] = {}

    async def estimate_cost(
        self,
        design_image_id: str,
        resources: list[IdentifiedResource],
        currency: Currency = Currency.INR,
    ) -> CostEstimationResponse:
        """Calculate estimated cost for identified resources.

        Fetches current spot prices and computes per-resource subtotals.
        Resources without available pricing are marked price_available=False
        and excluded from the total.

        Args:
            design_image_id: The design image ID for reference.
            resources: List of identified resources from the resource identifier.
            currency: Target currency for cost display (INR or USD).

        Returns:
            CostEstimationResponse with per-resource costs and total.
        """
        # Cache resources for later adjust_cost calls
        self._resource_cache[design_image_id] = list(resources)

        prices = await self._price_service.fetch_prices()

        cost_estimates: list[CostEstimate] = []
        total = 0.0
        prices_are_current = True
        prices_last_updated = datetime.now(timezone.utc)

        # Derive exchange rate from spot prices
        exchange_rate = self._derive_exchange_rate(prices)

        for resource in resources:
            estimate = self._calculate_resource_cost(
                resource, prices, currency, exchange_rate
            )
            cost_estimates.append(estimate)
            if estimate.price_available:
                total += estimate.subtotal

        # Determine staleness from prices
        if prices:
            any_price = next(iter(prices.values()))
            prices_are_current = any_price.get("is_current", True)
            fetched_at_str = any_price.get("fetched_at")
            if fetched_at_str:
                prices_last_updated = datetime.fromisoformat(fetched_at_str)
        else:
            prices_are_current = False

        return CostEstimationResponse(
            design_image_id=design_image_id,
            currency=currency,
            resources=cost_estimates,
            total_estimated_cost=round(total, 2),
            prices_last_updated=prices_last_updated,
            prices_are_current=prices_are_current,
        )

    async def adjust_cost(
        self,
        design_image_id: str,
        resource_name: str,
        new_quantity: float,
        currency: Currency = Currency.INR,
    ) -> CostEstimationResponse:
        """Recalculate cost after user adjusts a resource's quantity.

        Uses the cached resources from a prior estimate_cost call.

        Args:
            design_image_id: The design image ID.
            resource_name: Name of the resource to adjust.
            new_quantity: New quantity (grams for metals, carats for gems).
            currency: Target currency.

        Returns:
            Updated CostEstimationResponse with the adjusted quantity.

        Raises:
            ValueError: If design has no cached resources or resource not found.
        """
        if design_image_id not in self._resource_cache:
            raise ValueError(
                f"No resource data found for design '{design_image_id}'. "
                "Run estimate_cost first."
            )

        resources = self._resource_cache[design_image_id]

        # Find and adjust the matching resource
        found = False
        adjusted_resources = []
        for resource in resources:
            if resource.name.lower() == resource_name.lower():
                found = True
                adjusted = self._adjust_resource_quantity(resource, new_quantity)
                adjusted_resources.append(adjusted)
            else:
                adjusted_resources.append(resource)

        if not found:
            raise ValueError(
                f"Resource '{resource_name}' not found in design '{design_image_id}'."
            )

        return await self.estimate_cost(design_image_id, adjusted_resources, currency)

    async def convert_currency(
        self,
        design_image_id: str,
        resources: list[IdentifiedResource],
        target_currency: Currency,
    ) -> CostEstimationResponse:
        """Get cost estimate in a different currency.

        Args:
            design_image_id: The design image ID.
            resources: List of identified resources.
            target_currency: The target currency to display.

        Returns:
            CostEstimationResponse in the specified currency.
        """
        return await self.estimate_cost(design_image_id, resources, target_currency)

    def _resolve_metal_price_key(self, resource_name: str) -> Optional[str]:
        """Map a resource name to a price service material key.

        Args:
            resource_name: The human-readable resource name.

        Returns:
            The corresponding price key, or None if not found.
        """
        name_lower = resource_name.lower().strip()
        return METAL_NAME_TO_PRICE_KEY.get(name_lower)

    def _derive_exchange_rate(self, prices: dict[str, dict]) -> float:
        """Derive USD/INR exchange rate from spot prices.

        Uses gold prices to compute the rate. Falls back to the
        default rate if data is unavailable.

        Args:
            prices: Price data from PriceService.

        Returns:
            The USD to INR exchange rate.
        """
        gold_data = prices.get("gold_24k")
        if gold_data:
            inr = gold_data.get("price_per_gram_inr", 0)
            usd = gold_data.get("price_per_gram_usd", 0)
            if usd > 0:
                return inr / usd
        return DEFAULT_USD_INR_RATE

    def _calculate_resource_cost(
        self,
        resource: IdentifiedResource,
        prices: dict[str, dict],
        currency: Currency,
        exchange_rate: float,
    ) -> CostEstimate:
        """Calculate cost for a single identified resource.

        Args:
            resource: The identified resource.
            prices: Price data from PriceService.
            currency: Target currency.
            exchange_rate: Derived INR/USD exchange rate.

        Returns:
            CostEstimate for this resource.
        """
        if resource.type == ResourceType.METAL:
            return self._calculate_metal_cost(resource, prices, currency)
        else:
            return self._calculate_gem_cost(resource, currency, exchange_rate)

    def _calculate_metal_cost(
        self,
        resource: IdentifiedResource,
        prices: dict[str, dict],
        currency: Currency,
    ) -> CostEstimate:
        """Calculate cost for a metal resource.

        Args:
            resource: The metal resource.
            prices: Spot price data.
            currency: Target currency.

        Returns:
            CostEstimate for the metal.
        """
        unit = "gram"
        quantity = self._get_metal_quantity(resource)

        price_key = self._resolve_metal_price_key(resource.name)
        price_data = prices.get(price_key) if price_key else None

        if price_data is None:
            return CostEstimate(
                resource_name=resource.name,
                resource_type=resource.type,
                quantity=quantity,
                unit=unit,
                price_per_unit=0.0,
                subtotal=0.0,
                price_available=price_key is not None,
            )

        price_field = (
            "price_per_gram_inr" if currency == Currency.INR else "price_per_gram_usd"
        )
        price_per_unit = float(price_data.get(price_field, 0.0))
        subtotal = round(quantity * price_per_unit, 2)

        return CostEstimate(
            resource_name=resource.name,
            resource_type=resource.type,
            quantity=quantity,
            unit=unit,
            price_per_unit=price_per_unit,
            subtotal=subtotal,
            price_available=True,
        )

    def _calculate_gem_cost(
        self,
        resource: IdentifiedResource,
        currency: Currency,
        exchange_rate: float,
    ) -> CostEstimate:
        """Calculate cost for a gemstone or diamond resource.

        Uses GEM_PRICE_PER_CARAT_INR lookup table since spot price APIs
        don't provide gem pricing.

        Args:
            resource: The gem resource.
            currency: Target currency.
            exchange_rate: INR/USD exchange rate for conversion.

        Returns:
            CostEstimate for the gem.
        """
        unit = "carat"
        quantity = self._get_gem_quantity(resource)

        gem_name_lower = resource.name.lower().strip()
        price_inr = GEM_PRICE_PER_CARAT_INR.get(gem_name_lower)

        if price_inr is None:
            return CostEstimate(
                resource_name=resource.name,
                resource_type=resource.type,
                quantity=quantity,
                unit=unit,
                price_per_unit=0.0,
                subtotal=0.0,
                price_available=False,
            )

        if currency == Currency.INR:
            price_per_unit = price_inr
        else:
            price_per_unit = round(price_inr / exchange_rate, 2)

        subtotal = round(quantity * price_per_unit, 2)

        return CostEstimate(
            resource_name=resource.name,
            resource_type=resource.type,
            quantity=quantity,
            unit=unit,
            price_per_unit=price_per_unit,
            subtotal=subtotal,
            price_available=True,
        )

    def _get_metal_quantity(self, resource: IdentifiedResource) -> float:
        """Get the quantity in grams for a metal resource.

        Uses the midpoint of the estimated weight range.

        Args:
            resource: The identified metal resource.

        Returns:
            Quantity in grams.
        """
        if resource.estimated_weight_grams:
            min_w, max_w = resource.estimated_weight_grams
            return round((min_w + max_w) / 2, 2)
        return 0.0

    def _get_gem_quantity(self, resource: IdentifiedResource) -> float:
        """Get the quantity in carats for a gemstone/diamond resource.

        Uses the midpoint of the estimated carat range.

        Args:
            resource: The identified gem resource.

        Returns:
            Quantity in carats.
        """
        if resource.estimated_carat:
            min_c, max_c = resource.estimated_carat
            return round((min_c + max_c) / 2, 2)
        return 0.0

    def _adjust_resource_quantity(
        self, resource: IdentifiedResource, new_quantity: float
    ) -> IdentifiedResource:
        """Create a copy of the resource with adjusted quantity.

        Args:
            resource: Original resource.
            new_quantity: New quantity value.

        Returns:
            New IdentifiedResource with updated quantity fields.
        """
        if resource.type == ResourceType.METAL:
            return IdentifiedResource(
                name=resource.name,
                type=resource.type,
                confidence=resource.confidence,
                estimated_weight_grams=(new_quantity, new_quantity),
                estimated_carat=resource.estimated_carat,
                is_unidentified=resource.is_unidentified,
            )
        else:
            return IdentifiedResource(
                name=resource.name,
                type=resource.type,
                confidence=resource.confidence,
                estimated_weight_grams=resource.estimated_weight_grams,
                estimated_carat=(new_quantity, new_quantity),
                is_unidentified=resource.is_unidentified,
            )
