"""Material customization request and response models."""

from pydantic import BaseModel

from app.models.enums import MaterialType


class MaterialChangeRequest(BaseModel):
    """Request to apply a material change to an existing design."""

    design_image_id: str
    target_material: MaterialType


class MaterialChangeResponse(BaseModel):
    """Response after applying a material change."""

    original_image_id: str
    new_image_id: str
    new_image_url: str
    material_applied: MaterialType
    version_history: list[str]
