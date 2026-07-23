"""Live spot price service using gold-api.com (free, no API key required)."""

import logging
from datetime import datetime, timezone
from typing import Optional

import httpx

from app.config.settings import Settings

logger = logging.getLogger(__name__)

# Materials supported and their gold-api.com symbols
SUPPORTED_MATERIALS = {
    "gold_24k": {"symbol": "XAU", "display_name": "Gold 24K", "purity": 1.0},
    "gold_22k": {"symbol": "XAU", "display_name": "Gold 22K", "purity": 22 / 24},
    "gold_18k": {"symbol": "XAU", "display_name": "Gold 18K", "purity": 18 / 24},
    "silver": {"symbol": "XAG", "display_name": "Silver", "purity": 1.0},
    "platinum": {"symbol": "XPT", "display_name": "Platinum", "purity": 1.0},
}

# gold-api.com returns price per troy ounce
TROY_OZ_TO_GRAMS = 31.1035

# Base URL for the free API
GOLD_API_BASE = "https://api.gold-api.com"


class PriceService:
    """Service for fetching live spot prices from gold-api.com.

    This API is free, requires no API key, and has no rate limits.
    Returns prices per troy ounce which we convert to per-gram.
    Supports INR and USD directly.
    """

    def __init__(self, settings: Settings = None):
        if settings is None:
            from app.config.settings import get_settings
            settings = get_settings()
        self._settings = settings
        self._cache: Optional[dict[str, dict]] = None
        self._cache_time: Optional[datetime] = None

    async def fetch_prices(self) -> dict[str, dict]:
        """Fetch current live spot prices for gold, silver, and platinum.

        Uses gold-api.com free endpoints (no key needed).
        Caches results for 30 seconds as recommended by the API.

        Returns:
            Dict mapping material_name to price info:
            {
                "gold_24k": {
                    "price_per_gram_inr": float,
                    "price_per_gram_usd": float,
                    "fetched_at": str (ISO 8601),
                    "source": str,
                    "is_current": bool,
                }
            }
        """
        # Return cache if less than 30 seconds old
        if self._cache and self._cache_time:
            age = (datetime.now(timezone.utc) - self._cache_time).total_seconds()
            if age < 30:
                return self._cache

        # Fetch live prices
        prices = await self._fetch_live_prices()
        if prices:
            self._cache = prices
            self._cache_time = datetime.now(timezone.utc)
            return prices

        # If live fetch fails, return stale cache if available
        if self._cache:
            logger.warning("Live fetch failed, returning stale cached prices.")
            # Mark as not current
            stale = {}
            for k, v in self._cache.items():
                stale[k] = {**v, "is_current": False}
            return stale

        # Nothing available
        logger.error("No prices available.")
        return {}

    async def _fetch_live_prices(self) -> Optional[dict[str, dict]]:
        """Fetch prices from gold-api.com for all metals in both INR and USD."""
        try:
            # We need prices for XAU, XAG, XPT in both USD and INR
            symbols = ["XAU", "XAG", "XPT"]
            usd_prices: dict[str, float] = {}
            inr_prices: dict[str, float] = {}

            async with httpx.AsyncClient(timeout=10.0) as client:
                # Fetch USD prices
                for symbol in symbols:
                    resp = await client.get(f"{GOLD_API_BASE}/price/{symbol}")
                    resp.raise_for_status()
                    data = resp.json()
                    # Price is per troy ounce, convert to per gram
                    price_per_oz = data.get("price", 0)
                    usd_prices[symbol] = price_per_oz / TROY_OZ_TO_GRAMS

                # Fetch INR prices
                for symbol in symbols:
                    resp = await client.get(f"{GOLD_API_BASE}/price/{symbol}/INR")
                    resp.raise_for_status()
                    data = resp.json()
                    price_per_oz = data.get("price", 0)
                    inr_prices[symbol] = price_per_oz / TROY_OZ_TO_GRAMS

            # Build result
            now = datetime.now(timezone.utc).isoformat()
            result = {}

            for material_name, info in SUPPORTED_MATERIALS.items():
                symbol = info["symbol"]
                purity = info["purity"]

                usd_per_gram = usd_prices.get(symbol, 0) * purity
                inr_per_gram = inr_prices.get(symbol, 0) * purity

                result[material_name] = {
                    "price_per_gram_inr": round(inr_per_gram, 2),
                    "price_per_gram_usd": round(usd_per_gram, 2),
                    "fetched_at": now,
                    "source": "gold-api.com",
                    "is_current": True,
                }

            return result

        except Exception as e:
            logger.error("Failed to fetch live prices from gold-api.com: %s", e)
            return None
