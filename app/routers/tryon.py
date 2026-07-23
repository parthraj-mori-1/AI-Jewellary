"""Virtual try-on router.

Provides the endpoint for generating virtual try-on composite images
by overlaying selected jewelry onto user photos using Gemini.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.config.settings import get_settings
from app.middleware.auth import get_current_user
from app.models.tryon import TryOnResponse
from app.services.gemini_client import (
    GeminiImageClient,
    GeminiServiceError,
    GeminiTimeoutError,
)
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService
from app.services.validators import validate_image_upload
from app.services.virtual_tryon import VirtualTryOnService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tryon", tags=["Virtual Try-On"])


def _get_virtual_tryon_service() -> VirtualTryOnService:
    """Create a VirtualTryOnService instance with dependencies."""
    settings = get_settings()
    gemini_client = GeminiImageClient()
    storage_service = S3StorageService(settings)
    session_manager = SessionManager(settings)
    return VirtualTryOnService(
        settings=settings,
        gemini_client=gemini_client,
        storage_service=storage_service,
        session_manager=session_manager,
    )


@router.post("/generate", response_model=TryOnResponse)
async def generate_tryon(
    jewelry_image_id: str = Form(...),
    user_photo: Optional[UploadFile] = File(None),
    reuse_photo: bool = Form(False),
    user_id: str = Depends(get_current_user),
):
    """Generate a virtual try-on composite image.

    Composites a selected jewelry design onto the user's photo using
    Gemini 2.0 Flash image generation. Supports photo reuse so that
    subsequent try-on requests with different jewelry do not require
    re-uploading the photo.

    Args:
        jewelry_image_id: S3 key or ID of the jewelry design image (required).
        user_photo: Uploaded photo of the user (optional, JPEG/PNG/WebP, max 10 MB).
        reuse_photo: If True, reuse the previously uploaded photo from the session.
        user_id: Authenticated user ID (injected via dependency).

    Returns:
        TryOnResponse with composite_image_url, original_photo_url,
        jewelry_type_detected, and placement_body_part.

    Raises:
        HTTPException(400): If validation fails (no photo available, invalid input).
        HTTPException(408): If Gemini request times out.
        HTTPException(503): If Gemini service is unavailable.
    """
    # Validate: must provide either a photo or reuse_photo flag
    if user_photo is None and not reuse_photo:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "No photo provided for virtual try-on.",
                    "details": {
                        "field": "user_photo",
                        "reason": "Either upload a photo or set reuse_photo to true to use a previously uploaded photo.",
                        "suggestion": "Upload a photo (JPEG, PNG, or WebP, max 10 MB) or set reuse_photo=true if you have already uploaded one in this session.",
                    },
                }
            },
        )

    # Validate image upload if provided
    photo_bytes: Optional[bytes] = None
    if user_photo is not None:
        await validate_image_upload(user_photo)
        photo_bytes = await user_photo.read()

    # Get or create session for the user
    settings = get_settings()
    session_manager = SessionManager(settings)
    session_id = await session_manager.get_active_session_id(user_id)
    if session_id is None:
        session_id = await session_manager.create_session(user_id)

    # Call virtual try-on service
    service = _get_virtual_tryon_service()

    try:
        result = await service.generate_tryon(
            user_id=user_id,
            session_id=session_id,
            jewelry_image_id=jewelry_image_id,
            user_photo=photo_bytes,
            reuse_photo=reuse_photo,
        )
    except ValueError as e:
        logger.warning("Validation error in virtual try-on: %s", str(e))
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": str(e),
                    "details": {
                        "field": "user_photo",
                        "reason": str(e),
                        "suggestion": "Upload a clear photo containing exactly one person, or set reuse_photo=true if you previously uploaded one.",
                    },
                }
            },
        )
    except GeminiTimeoutError as e:
        logger.error("Gemini timeout during virtual try-on: %s", str(e))
        raise HTTPException(
            status_code=408,
            detail={
                "error": {
                    "code": "TIMEOUT_ERROR",
                    "message": "Virtual try-on generation timed out.",
                    "details": {
                        "field": None,
                        "reason": "The Gemini service took too long to generate the composite image.",
                        "suggestion": "Please retry the request. The service may be temporarily overloaded.",
                    },
                }
            },
        )
    except GeminiServiceError as e:
        logger.error("Gemini service error during virtual try-on: %s", str(e))
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "code": "SERVICE_UNAVAILABLE",
                    "message": "Virtual try-on service is temporarily unavailable.",
                    "details": {
                        "field": None,
                        "reason": "The Gemini image generation service encountered an error.",
                        "suggestion": "Please try again in a moment. If the issue persists, try a different jewelry design or photo.",
                    },
                }
            },
        )

    return result
