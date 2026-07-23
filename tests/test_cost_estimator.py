"""Unit tests for the CostEstimatorService."""

import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from app.models.cost import CostEstimate, CostEstimationResponse
from app.models.enums import Currency, ResourceType
from app.models.resource import IdentifiedResource
from app.services.cost_estimator import (
    CostEstimatorService,
    DEFAULT_USD_INR_RATE,
    GEM_PRICE_PER_CARAT_INR,
    METAL_NAME_TO_PRICE_KEY,
)


@pytest.fixture
def mock_settings():
    """Create mock settings for tests."""
    settings = MagicMock()
    settings.aws_region = "us-east-1"
    settings.aws_access_key_id = "test"
    settings.aws_secret_access_key = "test"
    settings.dynamodb_price_cache_table = "test-price-cache"
    settings.price_cache_ttl_seconds = 300
    settings.price_stale_max_hours = 24
    settings.metals_dev_api_key = "test-key"
    settings.metals_dev_base_url = "https://api.metals.dev/v1"
    settings.metals_live_base_url = "https://api.metals.live/v1"
    settings.exchange_rate_base_url = "https://api.exchangerate-api.com/v4"
    return settings


@pytest.fixture
def mock_price_service():
    """Create a mock PriceService that returns sample spot prices."""
    service = AsyncMock()
    service.fetch_prices = AsyncMock(return_value={
        "gold_24k": {
            "price_per_gram_inr": 6500.0,
            "price_per_gram_usd": 78.31,
            "fetched_at": "2024-01-15T10:00:00+00:00",
            "source": "metals.dev",
            "is_current": True,
        },
        "gold_22k": {
            "price_per_gram_inr": 5958.33,
            "price_per_gram_usd": 71.78,
            "fetched_at": "2024-01-15T10:00:00+00:00",
            "source": "metals.dev",
            "is_current": True,
        },
        "gold_18k": {
            "price_per_gram_inr": 4875.0,
            "price_per_gram_usd": 58.73,
            "fetched_at": "2024-01-15T10:00:00+00:00",
            "source": "metals.dev",
            "is_current": True,
        },
        "silver": {
            "price_per_gram_inr": 75.0,
            "price_per_gram_usd": 0.90,
            "fetched_at": "2024-01-15T10:00:00+00:00",
            "source": "metals.dev",
            "is_current": True,
        },
        "platinum": {
            "price_per_gram_inr": 2800.0,
            "price_per_gram_usd": 33.73,
            "fetched_at": "2024-01-15T10:00:00+00:00",
            "source": "metals.dev",
            "is_current": True,
        },
    })
    return service


@pytest.fixture
def cost_estimator(mock_price_service, mock_settings):
    """Create CostEstimatorService with mocked dependencies."""
    return CostEstimatorService(
        price_service=mock_price_service,
        settings=mock_settings,
    )


@pytest.fixture
def sample_resources():
    """Sample identified resources for testing."""
    return [
        IdentifiedResource(
            name="Yellow Gold",
            type=ResourceType.METAL,
            confidence=0.92,
            estimated_weight_grams=(5.0, 8.0),
            estimated_carat=None,
            is_unidentified=False,
        ),
        IdentifiedResource(
            name="Diamond",
            type=ResourceType.DIAMOND,
            confidence=0.88,
            estimated_weight_grams=None,
            estimated_carat=(0.5, 1.5),
            is_unidentified=False,
        ),
        IdentifiedResource(
            name="Silver",
            type=ResourceType.METAL,
            confidence=0.95,
            estimated_weight_grams=(10.0, 15.0),
            estimated_carat=None,
            is_unidentified=False,
        ),
    ]


class TestEstimateCost:
    """Tests for estimate_cost method."""

    @pytest.mark.asyncio
    async def test_estimate_cost_inr_default(self, cost_estimator, sample_resources):
        """Test cost estimation in INR (default currency)."""
        result = await cost_estimator.estimate_cost(
            design_image_id="design-123",
            resources=sample_resources,
            currency=Currency.INR,
        )

        assert isinstance(result, CostEstimationResponse)
        assert result.design_image_id == "design-123"
        assert result.currency == Currency.INR
        assert len(result.resources) == 3
        assert result.prices_are_current is True

    @pytest.mark.asyncio
    async def test_estimate_cost_usd(self, cost_estimator, sample_resources):
        """Test cost estimation in USD."""
        result = await cost_estimator.estimate_cost(
            design_image_id="design-123",
            resources=sample_resources,
            currency=Currency.USD,
        )

        assert result.currency == Currency.USD
        assert result.total_estimated_cost > 0

    @pytest.mark.asyncio
    async def test_total_is_sum_of_available_subtotals(self, cost_estimator, sample_resources):
        """Test that total equals sum of subtotals where price_available=True."""
        result = await cost_estimator.estimate_cost(
            design_image_id="design-123",
            resources=sample_resources,
            currency=Currency.INR,
        )

        expected_total = sum(
            est.subtotal for est in result.resources if est.price_available
        )
        assert abs(result.total_estimated_cost - round(expected_total, 2)) < 0.01

    @pytest.mark.asyncio
    async def test_unavailable_price_excluded_from_total(self, cost_estimator):
        """Test that resources with unavailable prices are excluded from total."""
        resources = [
            IdentifiedResource(
                name="Yellow Gold",
                type=ResourceType.METAL,
                confidence=0.9,
                estimated_weight_grams=(5.0, 5.0),
                is_unidentified=False,
            ),
            IdentifiedResource(
                name="Unknown Gem",
                type=ResourceType.GEMSTONE,
                confidence=0.8,
                estimated_carat=(1.0, 1.0),
                is_unidentified=False,
            ),
        ]

        result = await cost_estimator.estimate_cost(
            design_image_id="design-456",
            resources=resources,
            currency=Currency.INR,
        )

        # "Unknown Gem" is not in GEM_PRICE_PER_CARAT_INR, so price_available=False
        unknown_gem_est = next(
            r for r in result.resources if r.resource_name == "Unknown Gem"
        )
        assert unknown_gem_est.price_available is False
        assert unknown_gem_est.subtotal == 0.0

        # Total should only include gold
        gold_est = next(
            r for r in result.resources if r.resource_name == "Yellow Gold"
        )
        assert result.total_estimated_cost == gold_est.subtotal

    @pytest.mark.asyncio
    async def test_prices_are_current_false_when_stale(self, mock_settings):
        """Test prices_are_current=False when using stale cached prices."""
        stale_price_service = AsyncMock()
        stale_price_service.fetch_prices = AsyncMock(return_value={
            "gold_24k": {
                "price_per_gram_inr": 6500.0,
                "price_per_gram_usd": 78.31,
                "fetched_at": "2024-01-14T10:00:00+00:00",
                "source": "metals.dev",
                "is_current": False,
            },
        })

        estimator = CostEstimatorService(
            price_service=stale_price_service,
            settings=mock_settings,
        )

        resources = [
            IdentifiedResource(
                name="Yellow Gold",
                type=ResourceType.METAL,
                confidence=0.9,
                estimated_weight_grams=(5.0, 5.0),
                is_unidentified=False,
            ),
        ]

        result = await estimator.estimate_cost(
            design_image_id="design-789",
            resources=resources,
            currency=Currency.INR,
        )

        assert result.prices_are_current is False

    @pytest.mark.asyncio
    async def test_empty_prices_marks_not_current(self, mock_settings):
        """Test that empty spot prices result in prices_are_current=False."""
        empty_price_service = AsyncMock()
        empty_price_service.fetch_prices = AsyncMock(return_value={})

        estimator = CostEstimatorService(
            price_service=empty_price_service,
            settings=mock_settings,
        )

        resources = [
            IdentifiedResource(
                name="Yellow Gold",
                type=ResourceType.METAL,
                confidence=0.9,
                estimated_weight_grams=(5.0, 5.0),
                is_unidentified=False,
            ),
        ]

        result = await estimator.estimate_cost(
            design_image_id="design-empty",
            resources=resources,
            currency=Currency.INR,
        )

        assert result.prices_are_current is False
        # No prices available, so metal gets price_available=False
        assert result.total_estimated_cost == 0.0

    @pytest.mark.asyncio
    async def test_metal_cost_uses_midpoint_quantity(self, cost_estimator):
        """Test that metal cost uses midpoint of weight range."""
        resources = [
            IdentifiedResource(
                name="Yellow Gold",
                type=ResourceType.METAL,
                confidence=0.9,
                estimated_weight_grams=(4.0, 6.0),
                is_unidentified=False,
            ),
        ]

        result = await cost_estimator.estimate_cost(
            design_image_id="design-mid",
            resources=resources,
            currency=Currency.INR,
        )

        gold_est = result.resources[0]
        # Midpoint of (4.0, 6.0) = 5.0
        assert gold_est.quantity == 5.0
        # 5.0 grams * 6500 INR/gram = 32500
        assert gold_est.subtotal == 32500.0

    @pytest.mark.asyncio
    async def test_gem_cost_uses_midpoint_carat(self, cost_estimator):
        """Test that gem cost uses midpoint of carat range."""
        resources = [
            IdentifiedResource(
                name="Diamond",
                type=ResourceType.DIAMOND,
                confidence=0.9,
                estimated_carat=(1.0, 3.0),
                is_unidentified=False,
            ),
        ]

        result = await cost_estimator.estimate_cost(
            design_image_id="design-gem",
            resources=resources,
            currency=Currency.INR,
        )

        diamond_est = result.resources[0]
        # Midpoint of (1.0, 3.0) = 2.0
        assert diamond_est.quantity == 2.0
        assert diamond_est.unit == "carat"
        # 2.0 carats * 350000 INR/carat = 700000
        assert diamond_est.subtotal == 700000.0


class TestAdjustCost:
    """Tests for adjust_cost method."""

    @pytest.mark.asyncio
    async def test_adjust_cost_updates_quantity(self, cost_estimator, sample_resources):
        """Test that adjust_cost updates the resource quantity and recalculates."""
        # First, run an initial estimate to populate the cache
        await cost_estimator.estimate_cost(
            design_image_id="design-adj",
            resources=sample_resources,
            currency=Currency.INR,
        )

        # Adjust gold quantity to 10 grams
        result = await cost_estimator.adjust_cost(
            design_image_id="design-adj",
            resource_name="Yellow Gold",
            new_quantity=10.0,
            currency=Currency.INR,
        )

        gold_est = next(
            r for r in result.resources if r.resource_name == "Yellow Gold"
        )
        assert gold_est.quantity == 10.0
        # 10.0 grams * 6500 INR/gram = 65000
        assert gold_est.subtotal == 65000.0

    @pytest.mark.asyncio
    async def test_adjust_cost_not_found_design(self, cost_estimator):
        """Test ValueError when design has no cached resources."""
        with pytest.raises(ValueError, match="No resource data found"):
            await cost_estimator.adjust_cost(
                design_image_id="nonexistent-design",
                resource_name="Gold",
                new_quantity=5.0,
                currency=Currency.INR,
            )

    @pytest.mark.asyncio
    async def test_adjust_cost_not_found_resource(self, cost_estimator, sample_resources):
        """Test ValueError when resource name is not found."""
        await cost_estimator.estimate_cost(
            design_image_id="design-nf",
            resources=sample_resources,
            currency=Currency.INR,
        )

        with pytest.raises(ValueError, match="Resource .* not found"):
            await cost_estimator.adjust_cost(
                design_image_id="design-nf",
                resource_name="Nonexistent Metal",
                new_quantity=5.0,
                currency=Currency.INR,
            )

    @pytest.mark.asyncio
    async def test_adjust_cost_gem_quantity(self, cost_estimator, sample_resources):
        """Test adjusting gem carat quantity."""
        await cost_estimator.estimate_cost(
            design_image_id="design-gem-adj",
            resources=sample_resources,
            currency=Currency.INR,
        )

        result = await cost_estimator.adjust_cost(
            design_image_id="design-gem-adj",
            resource_name="Diamond",
            new_quantity=2.0,
            currency=Currency.INR,
        )

        diamond_est = next(
            r for r in result.resources if r.resource_name == "Diamond"
        )
        assert diamond_est.quantity == 2.0
        assert diamond_est.subtotal == 700000.0  # 2.0 * 350000


class TestCurrencyConversion:
    """Tests for currency conversion between INR and USD."""

    @pytest.mark.asyncio
    async def test_usd_conversion_for_metals(self, cost_estimator):
        """Test that USD metal prices come directly from spot prices."""
        resources = [
            IdentifiedResource(
                name="Yellow Gold",
                type=ResourceType.METAL,
                confidence=0.9,
                estimated_weight_grams=(5.0, 5.0),
                is_unidentified=False,
            ),
        ]

        result = await cost_estimator.estimate_cost(
            design_image_id="design-usd",
            resources=resources,
            currency=Currency.USD,
        )

        gold_est = result.resources[0]
        # USD price should come directly from spot_prices
        assert gold_est.price_per_unit == 78.31
        # 5.0 grams * 78.31 USD/gram = 391.55
        assert gold_est.subtotal == 391.55

    @pytest.mark.asyncio
    async def test_gem_usd_uses_exchange_rate(self, cost_estimator):
        """Test that gem USD prices use derived exchange rate from spot prices."""
        resources = [
            IdentifiedResource(
                name="Diamond",
                type=ResourceType.DIAMOND,
                confidence=0.9,
                estimated_carat=(1.0, 1.0),
                is_unidentified=False,
            ),
        ]

        result = await cost_estimator.estimate_cost(
            design_image_id="design-gem-usd",
            resources=resources,
            currency=Currency.USD,
        )

        diamond_est = result.resources[0]
        # Exchange rate derived from gold: 6500 / 78.31 ≈ 83.01
        # Diamond INR price: 350000 / 83.01 ≈ 4216.36
        assert diamond_est.price_available is True
        assert diamond_est.price_per_unit > 0
        # Verify it's roughly 350000 / 83 ≈ 4217
        assert 4000 < diamond_est.price_per_unit < 4500

    @pytest.mark.asyncio
    async def test_gem_usd_uses_default_rate_when_no_prices(self, mock_settings):
        """Test that gem USD falls back to DEFAULT_USD_INR_RATE without prices."""
        empty_price_service = AsyncMock()
        empty_price_service.fetch_prices = AsyncMock(return_value={})

        estimator = CostEstimatorService(
            price_service=empty_price_service,
            settings=mock_settings,
        )

        resources = [
            IdentifiedResource(
                name="Ruby",
                type=ResourceType.GEMSTONE,
                confidence=0.9,
                estimated_carat=(1.0, 1.0),
                is_unidentified=False,
            ),
        ]

        result = await estimator.estimate_cost(
            design_image_id="design-ruby-usd",
            resources=resources,
            currency=Currency.USD,
        )

        ruby_est = result.resources[0]
        # Gem has a known price so it's available even without spot prices
        assert ruby_est.price_available is True
        # 150000 / 83.0 ≈ 1807.23
        expected_price = round(150000.0 / DEFAULT_USD_INR_RATE, 2)
        assert ruby_est.price_per_unit == expected_price


class TestMetalNameMapping:
    """Tests for metal name to price key resolution."""

    def test_common_metal_names_resolve(self, cost_estimator):
        """Test that common metal names resolve to correct price keys."""
        assert cost_estimator._resolve_metal_price_key("Yellow Gold") == "gold_24k"
        assert cost_estimator._resolve_metal_price_key("Gold") == "gold_24k"
        assert cost_estimator._resolve_metal_price_key("Silver") == "silver"
        assert cost_estimator._resolve_metal_price_key("Platinum") == "platinum"
        assert cost_estimator._resolve_metal_price_key("Gold 22K") == "gold_22k"
        assert cost_estimator._resolve_metal_price_key("Rose Gold") == "gold_18k"

    def test_unknown_metal_returns_none(self, cost_estimator):
        """Test that unknown metals return None."""
        assert cost_estimator._resolve_metal_price_key("Titanium") is None
        assert cost_estimator._resolve_metal_price_key("Copper") is None


class TestEdgeCases:
    """Edge case tests."""

    @pytest.mark.asyncio
    async def test_zero_weight_resource(self, cost_estimator):
        """Test resource with no weight data."""
        resources = [
            IdentifiedResource(
                name="Yellow Gold",
                type=ResourceType.METAL,
                confidence=0.9,
                estimated_weight_grams=None,
                is_unidentified=False,
            ),
        ]

        result = await cost_estimator.estimate_cost(
            design_image_id="design-zero",
            resources=resources,
            currency=Currency.INR,
        )

        gold_est = result.resources[0]
        assert gold_est.quantity == 0.0
        assert gold_est.subtotal == 0.0
        # Price is available (spot price exists), just 0 quantity
        assert gold_est.price_available is True

    @pytest.mark.asyncio
    async def test_empty_resources_list(self, cost_estimator):
        """Test estimation with no resources."""
        result = await cost_estimator.estimate_cost(
            design_image_id="design-empty-res",
            resources=[],
            currency=Currency.INR,
        )

        assert result.total_estimated_cost == 0.0
        assert result.resources == []
