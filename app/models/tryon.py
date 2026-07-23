"""Virtual try-on request and response models."""

from pydantic import BaseModel


class TryOnRequest(BaseModel):
    """Request to generate a virtual try-on composite image."""

    jewelry_image_id: str
    reuse_photo: bool = False


class TryOnResponse(BaseModel):
    """Response containing the virtual try-on result."""

    composite_image_url: str
    original_photo_url: str
    jewelry_type_detected: str
    placement_body_part: str
