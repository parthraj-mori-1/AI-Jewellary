"""Resource identification models."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import ResourceType


class IdentifiedResource(BaseModel):
    """A single identified resource from a jewelry design image."""

    name: str
    type: ResourceType
    confidence: float = Field(..., ge=0.0, le=1.0)
    estimated_weight_grams: Optional[tuple[float, float]] = None
    estimated_carat: Optional[tuple[float, float]] = None
    is_unidentified: bool = False


class ResourceIdentificationResponse(BaseModel):
    """Response containing all identified resources in a design."""

    design_image_id: str
    resources: list[IdentifiedResource]
    analysis_timestamp: datetime
