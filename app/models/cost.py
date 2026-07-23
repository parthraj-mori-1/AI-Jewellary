"""Cost estimation models."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Currency, ResourceType


class CostEstimate(BaseModel):
    """Cost estimate for a single resource."""

    resource_name: str
    resource_type: ResourceType
    quantity: float
    unit: str
    price_per_unit: float
    subtotal: float
    price_available: bool


class CostEstimationResponse(BaseModel):
    """Full cost estimation response for a design."""

    design_image_id: str
    currency: Currency
    resources: list[CostEstimate]
    total_estimated_cost: float
    prices_last_updated: datetime
    prices_are_current: bool


class CostAdjustmentRequest(BaseModel):
    """Request to adjust resource quantity and recalculate cost."""

    design_image_id: str
    resource_name: str
    new_quantity: float = Field(..., gt=0)
    currency: Currency = Currency.INR
