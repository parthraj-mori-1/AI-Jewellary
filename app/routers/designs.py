"""Design generation router.

Provides the endpoint for generating jewelry design images from
text prompts and optional reference images, and refining existing designs.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.config.settings import get_settings
from app.middleware.auth import get_current_user
from app.models.design import DesignImage, DesignResponse
from app.models.session import SessionItem
from app.services.bedrock_client import (
    BedrockContentFilterError,
    BedrockImageClient,
    BedrockServiceError,
    BedrockTimeoutError,
)
from app.services.design_generator import DesignGeneratorService, _build_s3_url
from app.services.error_mapper import map_bedrock_error
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService
from app.services.validators import validate_image_upload, validate_text_prompt

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/designs", tags=["Design Generation"])


def _get_design_generator_service() -> DesignGeneratorService:
    """Create a DesignGeneratorService instance with dependencies."""
    settings = get_settings()
    bedrock_client = BedrockImageClient()
    storage_service = S3StorageService(settings)
    session_manager = SessionManager(settings)
    return DesignGeneratorService(
        bedrock_client=bedrock_client,
        storage_service=storage_service,
        session_manager=session_manager,
    )


@router.post("/generate", response_model=DesignResponse)
async def generate_designs(
    text_prompt: str = Form(...),
    image: Optional[UploadFile] = File(None),
    user_id: str = Depends(get_current_user),
):
    """Generate 4 jewelry design images from a text prompt and optional image.

    Accepts multipart form data with a required text prompt (10-1000 chars)
    and an optional reference image (JPEG, PNG, or WebP, max 10 MB, min 500x500).

    Returns a DesignResponse containing the session_id and exactly 4 generated
    design images with presigned URLs.

    Raises:
        HTTPException(400): If the text prompt is invalid or image is below minimum resolution.
        HTTPException(413): If the uploaded image exceeds 10 MB.
        HTTPException(415): If the uploaded image format is unsupported.
        HTTPException(500): If Bedrock encounters an error during generation.
    """
    # Validate text prompt (10-1000 characters)
    validate_text_prompt(text_prompt)

    # Validate image if provided
    image_bytes: Optional[bytes] = None
    if image is not None:
        await validate_image_upload(image)
        image_bytes = await image.read()

    # Get or create session for the user
    settings = get_settings()
    session_manager = SessionManager(settings)
    session_id = await session_manager.get_active_session_id(user_id)
    if session_id is None:
        session_id = await session_manager.create_session(user_id)

    # Call design generator service
    service = _get_design_generator_service()

    try:
        design_images = await service.generate_designs(
            user_id=user_id,
            session_id=session_id,
            text_prompt=text_prompt,
            image=image_bytes,
        )
    except (BedrockTimeoutError, BedrockContentFilterError, BedrockServiceError) as e:
        logger.error("Bedrock error during design generation: %s", str(e))
        error_response = map_bedrock_error(e)
        raise HTTPException(
            status_code=_get_status_code_for_bedrock_error(e),
            detail={
                "error": {
                    "code": error_response.code,
                    "message": error_response.message,
                    "details": error_response.details.model_dump()
                    if error_response.details
                    else None,
                }
            },
        )

    return DesignResponse(
        session_id=session_id,
        designs=design_images,
    )


@router.post("/refine", response_model=DesignResponse)
async def refine_design(
    design_image_id: str = Form(...),
    refinement_prompt: str = Form(...),
    user_id: str = Depends(get_current_user),
):
    """Refine an existing design with a text instruction.

    Takes an existing generated design and modifies it based on the
    refinement prompt (e.g., "add ruby stones", "make it more ornate").

    Args:
        design_image_id: The item_id of the design to refine.
        refinement_prompt: Text describing the changes (10-500 chars).
        user_id: The authenticated user (injected via dependency).

    Returns:
        A DesignResponse containing the refined design image.

    Raises:
        HTTPException(400): If the refinement prompt is invalid.
        HTTPException(404): If the design is not found in the session.
        HTTPException(410): If the session has expired.
        HTTPException(408/503): If Bedrock encounters an error.
    """
    # Validate refinement prompt length
    if len(refinement_prompt.strip()) < 10:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "INVALID_PROMPT",
                    "message": "Refinement prompt must be at least 10 characters.",
                }
            },
        )
    if len(refinement_prompt.strip()) > 500:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "INVALID_PROMPT",
                    "message": "Refinement prompt must not exceed 500 characters.",
                }
            },
        )

    settings = get_settings()
    session_manager = SessionManager(settings)

    # Get the user's active session
    session_id = await session_manager.get_active_session_id(user_id)
    if session_id is None:
        raise HTTPException(
            status_code=410,
            detail={
                "error": {
                    "code": "NO_SESSION",
                    "message": "No active session found. Please generate a design first.",
                }
            },
        )

    # Find the design item in the session to get its S3 key
    session = await session_manager.get_session(user_id, session_id)
    source_item = None
    for item in session.items:
        if item.item_id == design_image_id:
            source_item = item
            break

    if source_item is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "DESIGN_NOT_FOUND",
                    "message": f"Design '{design_image_id}' not found in the current session.",
                }
            },
        )

    # Download the original image from S3
    storage_service = S3StorageService(settings)
    try:
        image_bytes = await storage_service.download_image(source_item.image_url)
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "IMAGE_NOT_FOUND",
                    "message": "Original design image not found in storage.",
                }
            },
        )

    # Call Bedrock to refine the design
    bedrock_client = BedrockImageClient()
    try:
        refined_image_bytes = bedrock_client.generate_from_structure(
            prompt=refinement_prompt,
            image=image_bytes,
            control_strength=0.7,
        )
    except (BedrockTimeoutError, BedrockContentFilterError, BedrockServiceError) as e:
        logger.error("Bedrock error during design refinement: %s", str(e))
        error_response = map_bedrock_error(e)
        raise HTTPException(
            status_code=_get_status_code_for_bedrock_error(e),
            detail={
                "error": {
                    "code": error_response.code,
                    "message": error_response.message,
                    "details": error_response.details.model_dump()
                    if error_response.details
                    else None,
                }
            },
        )

    # Upload the refined image to S3
    image_key = await storage_service.upload_image(
        user_id=user_id,
        category="designs",
        image_bytes=refined_image_bytes,
        content_type="image/png",
    )

    # Build the direct S3 URL
    bucket = settings.s3_bucket_name
    region = settings.aws_region
    image_url = _build_s3_url(bucket, region, image_key)

    # Save to session with parent_id referencing the original design
    image_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    session_item = SessionItem(
        item_id=image_id,
        item_type="design",
        image_url=image_key,
        metadata={
            "refinement_prompt": refinement_prompt,
            "mode": "refine",
            "parent_design_id": design_image_id,
        },
        created_at=now,
        is_selected=False,
        parent_id=design_image_id,
    )
    await session_manager.add_item(user_id, session_id, session_item)

    # Build response
    design_image = DesignImage(
        image_id=image_id,
        url=image_url,
        thumbnail_url=image_url,
        created_at=now,
    )

    logger.info(
        "Refined design %s -> %s for user_id=%s",
        design_image_id,
        image_id,
        user_id,
    )

    return DesignResponse(
        session_id=session_id,
        designs=[design_image],
    )


def _get_status_code_for_bedrock_error(error: Exception) -> int:
    """Map a Bedrock error to the appropriate HTTP status code."""
    if isinstance(error, BedrockTimeoutError):
        return 408
    if isinstance(error, BedrockContentFilterError):
        return 400
    if isinstance(error, BedrockServiceError):
        return 503
    return 500
