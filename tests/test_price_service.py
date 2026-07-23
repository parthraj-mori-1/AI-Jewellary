"""Unit tests for the PriceService."""

import time
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch, MagicMock

import httpx
import pytest

from app.config.settings import Settings
from app.services.price_service import (
    PriceService,
    SUPPORTED_MATERIALS,
    TROY_OZ_TO_GRAMS,
)


@pytest.fixture
def settings():
    """Create test settings."""
    return Settings(
        metals_dev_api_key="test-api-key",
        metals_dev_base_url="https://api.metals.dev/v1",
        metals_live_base_url="https://api.metals.live/v1",
        exchange_rate_base_url="https://api.exchangerate-api.com/v4",
        price_cache_ttl_seconds=300,
        price_stale_max_hours=24,
        dynamodb_price_cache_table="jewelry-price-cache",
        aws_region="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


@pytest.fixture
def mock_dynamodb_table():
    """Create a mock DynamoDB table."""
    table = MagicMock()
    table.get_item = MagicMock(return_value={})
    table.put_item = MagicMock(return_value={})
    return table


@pytest.fixture
def price_service(settings, mock_dynamodb_table):
    """Create PriceService with mocked DynamoDB."""
    with patch("boto3.resource") as mock_resource:
        mock_resource.return_value.Table.return_value = mock_dynamodb_table
        service = PriceService(settings)
    return service


def _make_metals_dev_inr_response():
    """Create a realistic metals.dev INR response."""
    return {
        "metals": {
            "gold": 7500.0,
            "silver": 85.0,
            "platinum": 3200.0,
        }
    }


def _make_metals_dev_usd_response():
    """Create a realistic metals.dev USD response."""
    return {
        "metals": {
            "gold": 90.0,
            "silver": 1.02,
            "platinum": 38.4,
        }
    }


def _make_metals_live_response():
    """Create a metals.live spot response (USD per troy ounce)."""
    return [
        {"name": "Gold", "price": 2400.0},
        {"name": "Silver", "price": 28.0},
        {"name": "Platinum", "price": 1000.0},
    ]


def _make_exchange_rate_response():
    """Create an exchangerate-api response."""
    return {
        "rates": {
            "INR": 83.5,
            "EUR": 0.92,
        }
    }


class TestPriceServicePrimaryFetch:
    """Tests for fetching from metals.dev (primary API)."""

    @pytest.mark.asyncio
    async def test_fetch_from_primary_success(self, price_service):
        """Test successful fetch from metals.dev API."""
        mock_response_inr = MagicMock()
        mock_response_inr.status_code = 200
        mock_response_inr.raise_for_status = MagicMock()
        mock_response_inr.json.return_value = _make_metals_dev_inr_response()

        mock_response_usd = MagicMock()
        mock_response_usd.status_code = 200
        mock_response_usd.raise_for_status = MagicMock()
        mock_response_usd.json.return_value = _make_metals_dev_usd_response()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=[mock_response_inr, mock_response_usd])
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await price_service._fetch_from_primary()

        assert result is not None
        assert "gold_24k" in result
        assert "silver" in result
        assert "platinum" in result
        assert result["gold_24k"]["source"] == "metals.dev"
        assert result["gold_24k"]["price_per_gram_inr"] == 7500.0
        assert result["gold_24k"]["price_per_gram_usd"] == 90.0

    @pytest.mark.asyncio
    async def test_fetch_from_primary_applies_purity(self, price_service):
        """Test that purity factor is applied for gold variants."""
        mock_response_inr = MagicMock()
        mock_response_inr.raise_for_status = MagicMock()
        mock_response_inr.json.return_value = _make_metals_dev_inr_response()

        mock_response_usd = MagicMock()
        mock_response_usd.raise_for_status = MagicMock()
        mock_response_usd.json.return_value = _make_metals_dev_usd_response()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=[mock_response_inr, mock_response_usd])
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await price_service._fetch_from_primary()

        # Gold 22K should be 22/24 of gold_24k price
        assert result is not None
        expected_22k_inr = round(7500.0 * (22 / 24), 2)
        assert result["gold_22k"]["price_per_gram_inr"] == expected_22k_inr

    @pytest.mark.asyncio
    async def test_fetch_from_primary_no_api_key(self, settings, mock_dynamodb_table):
        """Test that missing API key returns None."""
        settings.metals_dev_api_key = ""
        with patch("boto3.resource") as mock_resource:
            mock_resource.return_value.Table.return_value = mock_dynamodb_table
            service = PriceService(settings)

        result = await service._fetch_from_primary()
        assert result is None

    @pytest.mark.asyncio
    async def test_fetch_from_primary_http_error(self, price_service):
        """Test that HTTP errors return None."""
        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=httpx.HTTPError("Connection failed"))
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await price_service._fetch_from_primary()

        assert result is None


class TestPriceServiceFallbackFetch:
    """Tests for fallback to metals.live + exchangerate-api."""

    @pytest.mark.asyncio
    async def test_fetch_from_fallback_success(self, price_service):
        """Test successful fetch from fallback APIs."""
        mock_metals_response = MagicMock()
        mock_metals_response.raise_for_status = MagicMock()
        mock_metals_response.json.return_value = _make_metals_live_response()

        mock_exchange_response = MagicMock()
        mock_exchange_response.raise_for_status = MagicMock()
        mock_exchange_response.json.return_value = _make_exchange_rate_response()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(
                side_effect=[mock_metals_response, mock_exchange_response]
            )
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await price_service._fetch_from_fallback()

        assert result is not None
        assert "gold_24k" in result
        assert result["gold_24k"]["source"] == "metals.live+exchangerate-api"

        # Verify conversion: price_usd/oz -> price_usd/gram
        expected_usd_per_gram = 2400.0 / TROY_OZ_TO_GRAMS
        assert result["gold_24k"]["price_per_gram_usd"] == round(expected_usd_per_gram, 2)

        # Verify INR: usd_per_gram * exchange_rate
        expected_inr_per_gram = expected_usd_per_gram * 83.5
        assert result["gold_24k"]["price_per_gram_inr"] == round(expected_inr_per_gram, 2)

    @pytest.mark.asyncio
    async def test_fetch_from_fallback_http_error(self, price_service):
        """Test that HTTP errors in fallback return None."""
        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=httpx.HTTPError("Timeout"))
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await price_service._fetch_from_fallback()

        assert result is None

    @pytest.mark.asyncio
    async def test_fetch_from_fallback_no_inr_rate(self, price_service):
        """Test that missing INR exchange rate returns None."""
        mock_metals_response = MagicMock()
        mock_metals_response.raise_for_status = MagicMock()
        mock_metals_response.json.return_value = _make_metals_live_response()

        mock_exchange_response = MagicMock()
        mock_exchange_response.raise_for_status = MagicMock()
        mock_exchange_response.json.return_value = {"rates": {"EUR": 0.92}}

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(
                side_effect=[mock_metals_response, mock_exchange_response]
            )
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await price_service._fetch_from_fallback()

        assert result is None


class TestPriceServiceCache:
    """Tests for DynamoDB caching logic."""

    def test_is_cache_fresh_within_ttl(self, price_service):
        """Test fresh cache detection."""
        now = datetime.now(timezone.utc)
        cached = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": now.isoformat(),
                "source": "metals.dev",
            }
        }
        assert price_service._is_cache_fresh(cached) is True

    def test_is_cache_fresh_stale(self, price_service):
        """Test stale cache detection."""
        old_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        cached = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": old_time.isoformat(),
                "source": "metals.dev",
            }
        }
        assert price_service._is_cache_fresh(cached) is False

    def test_is_within_stale_limit_valid(self, price_service):
        """Test stale limit within 24 hours."""
        old_time = datetime.now(timezone.utc) - timedelta(hours=12)
        cached = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": old_time.isoformat(),
                "source": "metals.dev",
            }
        }
        assert price_service._is_within_stale_limit(cached) is True

    def test_is_within_stale_limit_expired(self, price_service):
        """Test stale limit beyond 24 hours."""
        old_time = datetime.now(timezone.utc) - timedelta(hours=25)
        cached = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": old_time.isoformat(),
                "source": "metals.dev",
            }
        }
        assert price_service._is_within_stale_limit(cached) is False


class TestPriceServiceFetchPrices:
    """Tests for the main fetch_prices() orchestration method."""

    @pytest.mark.asyncio
    async def test_returns_fresh_cache(self, price_service):
        """Test that fresh cache is returned directly without API calls."""
        now = datetime.now(timezone.utc)
        cached_data = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": now.isoformat(),
                "source": "metals.dev",
            }
        }

        with patch.object(
            price_service, "_get_cached_prices", new_callable=AsyncMock
        ) as mock_cache:
            mock_cache.return_value = cached_data

            result = await price_service.fetch_prices()

        assert result["gold_24k"]["is_current"] is True
        assert result["gold_24k"]["price_per_gram_inr"] == 7500.0

    @pytest.mark.asyncio
    async def test_fetches_primary_on_stale_cache(self, price_service):
        """Test that stale cache triggers primary API fetch."""
        old_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        stale_cache = {
            "gold_24k": {
                "price_per_gram_inr": 7000.0,
                "price_per_gram_usd": 84.0,
                "fetched_at": old_time.isoformat(),
                "source": "metals.dev",
            }
        }
        fresh_prices = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "source": "metals.dev",
            }
        }

        with patch.object(
            price_service, "_get_cached_prices", new_callable=AsyncMock
        ) as mock_cache, patch.object(
            price_service, "_fetch_from_primary", new_callable=AsyncMock
        ) as mock_primary, patch.object(
            price_service, "_update_cache", new_callable=AsyncMock
        ):
            mock_cache.return_value = stale_cache
            mock_primary.return_value = fresh_prices

            result = await price_service.fetch_prices()

        assert result["gold_24k"]["is_current"] is True
        assert result["gold_24k"]["price_per_gram_inr"] == 7500.0

    @pytest.mark.asyncio
    async def test_falls_back_when_primary_fails(self, price_service):
        """Test fallback is used when primary fails."""
        fallback_prices = {
            "gold_24k": {
                "price_per_gram_inr": 7400.0,
                "price_per_gram_usd": 88.8,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "source": "metals.live+exchangerate-api",
            }
        }

        with patch.object(
            price_service, "_get_cached_prices", new_callable=AsyncMock
        ) as mock_cache, patch.object(
            price_service, "_fetch_from_primary", new_callable=AsyncMock
        ) as mock_primary, patch.object(
            price_service, "_fetch_from_fallback", new_callable=AsyncMock
        ) as mock_fallback, patch.object(
            price_service, "_update_cache", new_callable=AsyncMock
        ):
            mock_cache.return_value = None
            mock_primary.return_value = None
            mock_fallback.return_value = fallback_prices

            result = await price_service.fetch_prices()

        assert result["gold_24k"]["source"] == "metals.live+exchangerate-api"
        assert result["gold_24k"]["is_current"] is True

    @pytest.mark.asyncio
    async def test_returns_stale_when_all_apis_fail(self, price_service):
        """Test stale prices are returned when all APIs fail."""
        old_time = datetime.now(timezone.utc) - timedelta(hours=12)
        stale_cache = {
            "gold_24k": {
                "price_per_gram_inr": 7000.0,
                "price_per_gram_usd": 84.0,
                "fetched_at": old_time.isoformat(),
                "source": "metals.dev",
            }
        }

        with patch.object(
            price_service, "_get_cached_prices", new_callable=AsyncMock
        ) as mock_cache, patch.object(
            price_service, "_fetch_from_primary", new_callable=AsyncMock
        ) as mock_primary, patch.object(
            price_service, "_fetch_from_fallback", new_callable=AsyncMock
        ) as mock_fallback:
            mock_cache.return_value = stale_cache
            mock_primary.return_value = None
            mock_fallback.return_value = None

            result = await price_service.fetch_prices()

        assert result["gold_24k"]["is_current"] is False
        assert result["gold_24k"]["price_per_gram_inr"] == 7000.0

    @pytest.mark.asyncio
    async def test_returns_empty_when_nothing_available(self, price_service):
        """Test empty dict is returned when no data is available."""
        with patch.object(
            price_service, "_get_cached_prices", new_callable=AsyncMock
        ) as mock_cache, patch.object(
            price_service, "_fetch_from_primary", new_callable=AsyncMock
        ) as mock_primary, patch.object(
            price_service, "_fetch_from_fallback", new_callable=AsyncMock
        ) as mock_fallback:
            mock_cache.return_value = None
            mock_primary.return_value = None
            mock_fallback.return_value = None

            result = await price_service.fetch_prices()

        assert result == {}


class TestPriceServiceFormatResponse:
    """Tests for response formatting."""

    def test_format_response_current(self, price_service):
        """Test formatting with is_current=True."""
        prices = {
            "gold_24k": {
                "price_per_gram_inr": 7500.0,
                "price_per_gram_usd": 90.0,
                "fetched_at": "2024-01-01T12:00:00+00:00",
                "source": "metals.dev",
            }
        }
        result = price_service._format_response(prices, is_current=True)

        assert result["gold_24k"]["is_current"] is True
        assert result["gold_24k"]["price_per_gram_inr"] == 7500.0
        assert result["gold_24k"]["price_per_gram_usd"] == 90.0
        assert result["gold_24k"]["fetched_at"] == "2024-01-01T12:00:00+00:00"
        assert result["gold_24k"]["source"] == "metals.dev"

    def test_format_response_stale(self, price_service):
        """Test formatting with is_current=False."""
        prices = {
            "silver": {
                "price_per_gram_inr": 85.0,
                "price_per_gram_usd": 1.02,
                "fetched_at": "2024-01-01T00:00:00+00:00",
                "source": "metals.live+exchangerate-api",
            }
        }
        result = price_service._format_response(prices, is_current=False)

        assert result["silver"]["is_current"] is False


class TestSupportedMaterials:
    """Tests for the supported materials configuration."""

    def test_all_materials_have_required_keys(self):
        """Verify all materials have necessary configuration."""
        for name, info in SUPPORTED_MATERIALS.items():
            assert "metals_dev_key" in info
            assert "display_name" in info

    def test_purity_values_are_valid(self):
        """Verify purity factors are between 0 and 1."""
        for name, info in SUPPORTED_MATERIALS.items():
            purity = info.get("purity", 1.0)
            assert 0 < purity <= 1.0, f"{name} has invalid purity: {purity}"

    def test_expected_materials_present(self):
        """Verify expected materials exist in the mapping."""
        expected = {"gold_24k", "gold_22k", "gold_18k", "silver", "platinum"}
        assert set(SUPPORTED_MATERIALS.keys()) == expected
