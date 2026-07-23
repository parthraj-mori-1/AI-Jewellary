"""Accessory matching router.

Provides endpoints for generating matching accessories and browsing
the sample gallery of pre-loaded jewelry images.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.config.settings import Settings, get_settings
from app.middleware.auth import get_current_user
from app.models.accessory import AccessoryMatchResponse
from app.models.design import DesignImage
from app.models.enums import AccessoryType
from app.services.accessory_matcher import (
    AccessoryMatcherService,
    StyleIdentificationError,
)
from app.services.sample_gallery import SampleGalleryService
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService
from app.services.validators import validate_image_upload

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/accessories", tags=["Accessory Matching"])


def _get_accessory_matcher_service(settings: Settings) -> AccessoryMatcherService:
    """Create an AccessoryMatcherService instance with dependencies."""
    storage = S3StorageService(settings)
    session_manager = SessionManager(settings)
    return AccessoryMatcherService(
        settings=settings,
        storage=storage,
        session_manager=session_manager,
    )


def _get_sample_gallery_service(settings: Settings) -> SampleGalleryService:
    """Create a SampleGalleryService instance."""
    return SampleGalleryService(settings)


def _parse_accessory_types(accessory_types_str: str) -> list[AccessoryType]:
    """Parse a comma-separated string of accessory types into a list of AccessoryType enums.

    Args:
        accessory_types_str: Comma-separated string of accessory type values.

    Returns:
        List of validated AccessoryType enum values.

    Raises:
        HTTPException(400): If any accessory type value is invalid or the list is empty.
    """
    raw_types = [t.strip() for t in accessory_types_str.split(",") if t.strip()]

    if not raw_types:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "At least one accessory type must be specified.",
                    "details": {
                        "field": "accessory_types",
                        "reason": "The accessory_types field is empty.",
                        "suggestion": f"Provide one or more comma-separated values from: {', '.join(e.value for e in AccessoryType)}",
                    },
                }
            },
        )

    parsed_types: list[AccessoryType] = []
    for raw_type in raw_types:
        try:
            parsed_types.append(AccessoryType(raw_type))
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": f"Invalid accessory type: '{raw_type}'.",
                        "details": {
                            "field": "accessory_types",
                            "reason": f"'{raw_type}' is not a supported accessory type.",
                            "suggestion": f"Use one or more of: {', '.join(e.value for e in AccessoryType)}",
                        },
                    }
                },
            )

    return parsed_types


@router.post("/match", response_model=AccessoryMatchResponse)
async def match_accessories(
    source_image_id: Optional[str] = Form(None),
    sample_id: Optional[str] = Form(None),
    accessory_types: str = Form(...),
    image: Optional[UploadFile] = File(None),
    user_id: str = Depends(get_current_user),
):
    """Generate matching accessories for a source jewelry piece.

    Accepts a source image from one of three modes:
    - source_image_id: An image already in the user's session
    - image: A directly uploaded image file (JPEG, PNG, WebP, max 10 MB)
    - sample_id: A pre-loaded sample gallery image ID

    Generates at least 2 design images per requested accessory type that maintain
    visual coherence with the source piece.

    Args:
        source_image_id: S3 key of an image from the session (optional).
        sample_id: ID of a sample gallery image (optional).
        accessory_types: Comma-separated list of AccessoryType values (required).
        image: Directly uploaded image file (optional).
        user_id: Authenticated user ID (injected via dependency).

    Returns:
        AccessoryMatchResponse with matched accessories grouped by type.

    Raises:
        HTTPException(400): If no source is provided, accessory_types are invalid,
            or style identification fails after retries.
        HTTPException(413): If uploaded image exceeds 10 MB.
        HTTPException(415): If uploaded image format is unsupported.
    """
    # Parse accessory types from comma-separated string
    parsed_types = _parse_accessory_types(accessory_types)

    # Validate image upload if provided
    upload_file: Optional[UploadFile] = None
    if image is not None:
        await validate_image_upload(image)
        upload_file = image

    # Ensure at least one source is provided
    if not source_image_id and upload_file is None and not sample_id:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "No source image provided.",
                    "details": {
                        "field": "source",
                        "reason": "You must provide a session image ID, upload an image, or select a sample from the gallery.",
                        "suggestion": "Upload a jewelry image, select a design from your session, or choose a sample from the gallery.",
                    },
                }
            },
        )

    # Get or create session
    settings = get_settings()
    session_manager = SessionManager(settings)
    session_id = await session_manager.get_active_session_id(user_id)
    if session_id is None:
        session_id = await session_manager.create_session(user_id)

    # Call accessory matcher service
    service = _get_accessory_matcher_service(settings)

    try:
        matches = await service.match_accessories(
            source_image_id=source_image_id,
            source_upload=upload_file,
            sample_id=sample_id,
            accessory_types=parsed_types,
            user_id=user_id,
            session_id=session_id,
        )
    except ValueError as e:
        logger.error("Validation error in accessory matching: %s", str(e))
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": str(e),
                    "details": {
                        "field": "source",
                        "reason": str(e),
                        "suggestion": "Provide a valid source image: upload a new image, use a session image ID, or select a sample.",
                    },
                }
            },
        )
    except StyleIdentificationError as e:
        logger.warning("Style identification failed: %s", str(e))
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "STYLE_IDENTIFICATION_ERROR",
                    "message": str(e),
                    "details": {
                        "field": "source",
                        "reason": "The system could not identify the style of the source jewelry after multiple attempts.",
                        "suggestion": "Please provide a clearer image or add a text description of the jewelry piece. You may also try a different image.",
                    },
                }
            },
        )

    # Determine the source_image_id for the response
    response_source_id = source_image_id or sample_id or "uploaded"

    return AccessoryMatchResponse(
        source_image_id=response_source_id,
        matches=matches,
    )


@router.get("/samples")
async def get_sample_gallery(
    user_id: str = Depends(get_current_user),
):
    """Get the sample gallery of pre-loaded jewelry images.

    Returns a list of sample images that users can select as a base
    for accessory matching without uploading their own images.

    Returns:
        List of sample metadata dicts with id, image_url, and jewelry_type.
    """
    settings = get_settings()
    service = _get_sample_gallery_service(settings)

    try:
        samples = await service.get_samples()
    except Exception as e:
        logger.error("Failed to fetch sample gallery: %s", str(e))
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "code": "SERVICE_UNAVAILABLE",
                    "message": "Sample gallery is temporarily unavailable.",
                    "details": {
                        "field": None,
                        "reason": "Could not retrieve samples from storage.",
                        "suggestion": "Please try again in a moment.",
                    },
                }
            },
        )

    return samples
