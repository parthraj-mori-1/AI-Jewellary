"""Accessory matching request and response models."""

from typing import Optional

from pydantic import BaseModel, Field

from app.models.design import DesignImage
from app.models.enums import AccessoryType


class AccessoryMatchRequest(BaseModel):
    """Request to generate matching accessories for a jewelry piece."""

    source_image_id: Optional[str] = None
    sample_id: Optional[str] = None
    accessory_types: list[AccessoryType] = Field(..., min_length=1)


class AccessoryMatchResponse(BaseModel):
    """Response containing matched accessories grouped by type."""

    source_image_id: str
    matches: dict[AccessoryType, list[DesignImage]]
