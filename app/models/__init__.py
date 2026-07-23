"""Pydantic data models for the AI Jewelry Design Assistant."""

from app.models.enums import AccessoryType, Currency, MaterialType, ResourceType
from app.models.design import DesignImage, DesignRequest, DesignResponse
from app.models.material import MaterialChangeRequest, MaterialChangeResponse
from app.models.accessory import AccessoryMatchRequest, AccessoryMatchResponse
from app.models.resource import IdentifiedResource, ResourceIdentificationResponse
from app.models.cost import CostAdjustmentRequest, CostEstimate, CostEstimationResponse
from app.models.tryon import TryOnRequest, TryOnResponse
from app.models.session import Session, SessionItem
from app.models.errors import ErrorDetail, ErrorResponse

__all__ = [
    # Enums
    "MaterialType",
    "AccessoryType",
    "ResourceType",
    "Currency",
    # Design
    "DesignImage",
    "DesignRequest",
    "DesignResponse",
    # Material
    "MaterialChangeRequest",
    "MaterialChangeResponse",
    # Accessory
    "AccessoryMatchRequest",
    "AccessoryMatchResponse",
    # Resource
    "IdentifiedResource",
    "ResourceIdentificationResponse",
    # Cost
    "CostEstimate",
    "CostEstimationResponse",
    "CostAdjustmentRequest",
    # Try-on
    "TryOnRequest",
    "TryOnResponse",
    # Session
    "SessionItem",
    "Session",
    # Errors
    "ErrorDetail",
    "ErrorResponse",
]
