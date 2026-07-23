"""Error response models."""

from typing import Optional

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """Detailed error information."""

    field: Optional[str] = None
    reason: str
    suggestion: Optional[str] = None


class ErrorResponse(BaseModel):
    """Standardized API error response."""

    code: str
    message: str
    details: Optional[ErrorDetail] = None
