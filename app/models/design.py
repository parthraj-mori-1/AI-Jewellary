"""Design generation request and response models."""

from datetime import datetime

from pydantic import BaseModel, Field


class DesignImage(BaseModel):
    """A single generated design image."""

    image_id: str
    url: str
    thumbnail_url: str
    created_at: datetime


class DesignRequest(BaseModel):
    """Request to generate jewelry designs from a text prompt."""

    text_prompt: str = Field(..., min_length=10, max_length=1000)


class DesignResponse(BaseModel):
    """Response containing generated design images."""

    session_id: str
    designs: list[DesignImage] = Field(..., min_length=1)
