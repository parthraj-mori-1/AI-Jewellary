"""Material customization router.

Provides endpoints for applying material changes to jewelry designs
and retrieving material version history.
"""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.config.settings import get_settings
from app.middleware.auth import get_current_user
from app.models.material import MaterialChangeRequest, MaterialChangeResponse
from app.services.bedrock_client import BedrockImageClient
from app.services.material_customizer import (
    MaterialCustomizationError,
    MaterialCustomizerService,
)
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/designs", tags=["Material Customization"])

MATERIAL_GENERATION_TIMEOUT_SECONDS = 15


def _get_material_customizer_service() -> MaterialCustomizerService:
    """Create a MaterialCustomizerService instance with dependencies."""
    settings = get_settings()
    storage_service = S3StorageService(settings)
    session_manager = SessionManager(settings)
    bedrock_client = BedrockImageClient()
    return MaterialCustomizerService(
        storage_service=storage_service,
        session_manager=session_manager,
        bedrock_client=bedrock_client,
        settings=settings,
    )


@router.post("/{design_id}/material", response_model=MaterialChangeResponse)
async def apply_material(
    design_id: str,
    request: MaterialChangeRequest,
    user_id: str = Depends(get_current_user),
):
    """Apply a material change to an existing jewelry design.

    Takes a design image ID and a target material, then generates a new
    image showing the design rendered in the selected material while
    preserving the original shape and proportions.

    Args:
        design_id: The ID of the design to apply material change to.
        request: The material change request containing target material.
        user_id: The authenticated user's ID (from JWT).

    Returns:
        MaterialChangeResponse with new image details and version history.

    Raises:
        HTTPException(400): If material customization fails (with alternatives).
        HTTPException(408): If material generation exceeds 15s timeout.
        HTTPException(410): If session has expired.
    """
    settings = get_settings()
    session_manager = SessionManager(settings)

    # Get active session for user
    session_id = await session_manager.get_active_session_id(user_id)
    if session_id is None:
        raise HTTPException(
            status_code=404,
            detail="No active session found. Please start a design session first.",
        )

    service = _get_material_customizer_service()

    try:
        result = await asyncio.wait_for(
            service.apply_material(
                design_image_id=design_id,
                target_material=request.target_material,
                user_id=user_id,
                session_id=session_id,
            ),
            timeout=MATERIAL_GENERATION_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "Material generation timed out for design %s, user %s",
            design_id,
            user_id,
        )
        raise HTTPException(
            status_code=408,
            detail="Material generation timed out. Please try again.",
        )
    except MaterialCustomizationError as e:
        logger.warning(
            "Material customization failed for design %s: %s",
            design_id,
            e.message,
        )
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "MATERIAL_CUSTOMIZATION_ERROR",
                    "message": e.message,
                    "alternatives": [m.value for m in e.alternatives],
                }
            },
        )
    except ValueError as e:
        raise HTTPException(
            status_code=404,
            detail=str(e),
        )

    return result


@router.get("/{design_id}/history", response_model=list[str])
async def get_material_history(
    design_id: str,
    user_id: str = Depends(get_current_user),
):
    """Get the material version history for a design.

    Returns the complete version history chain from the original design
    through all material changes, in chronological order.

    Args:
        design_id: The ID of the design to get history for.
        user_id: The authenticated user's ID (from JWT).

    Returns:
        List of image IDs in chronological order (original first).

    Raises:
        HTTPException(404): If no active session found.
        HTTPException(410): If session has expired.
    """
    settings = get_settings()
    session_manager = SessionManager(settings)

    # Get active session for user
    session_id = await session_manager.get_active_session_id(user_id)
    if session_id is None:
        raise HTTPException(
            status_code=404,
            detail="No active session found. Please start a design session first.",
        )

    service = _get_material_customizer_service()

    try:
        history = await service._get_version_history(
            user_id=user_id,
            session_id=session_id,
            design_image_id=design_id,
        )
    except Exception as e:
        logger.error(
            "Failed to get version history for design %s: %s",
            design_id,
            str(e),
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve version history.",
        )

    return history
