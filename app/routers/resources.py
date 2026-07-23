"""Resource identification router endpoints.

Provides endpoints for identifying materials, gems, and metals in
jewelry design images, and for manually specifying resources when
automatic identification fails or has low confidence.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.config.settings import get_settings
from app.middleware.auth import get_current_user
from app.models.enums import ResourceType
from app.models.resource import IdentifiedResource, ResourceIdentificationResponse
from app.services.resource_identifier import (
    ResourceIdentifierService,
    ResourceIdentificationError,
    ResourceIdentificationTimeoutError,
)
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService

router = APIRouter(prefix="/resources", tags=["Resource Identification"])


# --- Request/Response Models ---


class ResourceIdentifyRequest(BaseModel):
    """Request body for identifying resources in a design image."""

    design_image_id: str = Field(
        ..., description="The session item ID of the design image to analyze"
    )


class ManualResourceRequest(BaseModel):
    """Request body for manually specifying a resource."""

    name: str = Field(..., min_length=1, max_length=100, description="Resource name")
    type: ResourceType = Field(..., description="Resource type: metal, gemstone, or diamond")
    estimated_weight_grams: Optional[tuple[float, float]] = Field(
        None, description="Estimated weight range in grams (min, max) for metals"
    )
    estimated_carat: Optional[tuple[float, float]] = Field(
        None, description="Estimated carat range (min, max) for gemstones/diamonds"
    )


class ResourceIdentifyResponse(BaseModel):
    """Response containing identified resources alongside the design reference."""

    design_image_id: str
    design_image_url: str
    resources: list[IdentifiedResource]
    analysis_timestamp: str


class ManualResourceResponse(BaseModel):
    """Response after manually specifying a resource."""

    design_image_id: str
    resource: IdentifiedResource
    message: str


class TimeoutErrorResponse(BaseModel):
    """Response when resource identification times out."""

    error: str
    code: str
    design_image_id: str
    retry_available: bool
    manual_input_available: bool
    message: str


# --- Dependency factories ---


def _get_session_manager() -> SessionManager:
    """Create a SessionManager instance with current settings."""
    return SessionManager(get_settings())


def _get_storage_service() -> S3StorageService:
    """Create an S3StorageService instance with current settings."""
    return S3StorageService(get_settings())


def _get_resource_identifier() -> ResourceIdentifierService:
    """Create a ResourceIdentifierService instance."""
    return ResourceIdentifierService()


# --- Endpoints ---


@router.post("/identify", response_model=ResourceIdentifyResponse)
async def identify_resources(
    request: ResourceIdentifyRequest,
    user_id: str = Depends(get_current_user),
):
    """Identify materials, gems, and metals in a jewelry design image.

    Analyzes the specified design image using vision AI to detect resources
    with confidence scores. Resources below 70% confidence are flagged as
    unidentified and can be manually specified via the manual endpoint.

    Args:
        request: Contains the design_image_id to analyze.

    Returns:
        Resource breakdown alongside the design image reference.

    Raises:
        HTTPException(404): If the design image is not found in the session.
        HTTPException(408): If analysis times out after retries.
        HTTPException(410): If the session has expired.
        HTTPException(500): If analysis fails for other reasons.
    """
    session_manager = _get_session_manager()
    storage_service = _get_storage_service()
    resource_identifier = _get_resource_identifier()

    # Get the user's active session
    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    # Get session to find the design item
    session = await session_manager.get_session(user_id, active_session_id)
    design_item = None
    for item in session.items:
        if item.item_id == request.design_image_id:
            design_item = item
            break

    if design_item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Design image '{request.design_image_id}' not found in session.",
        )

    # Get the image from S3
    image_url = design_item.image_url
    try:
        image_bytes = await _download_image_from_s3(storage_service, image_url)
    except Exception:
        raise HTTPException(
            status_code=404,
            detail="Could not retrieve design image from storage.",
        )

    # Determine media type from the image_url/key
    media_type = _get_media_type_from_key(image_url)

    # Invoke resource identification
    try:
        result: ResourceIdentificationResponse = resource_identifier.identify_resources(
            design_image_id=request.design_image_id,
            image_bytes=image_bytes,
            user_id=user_id,
            session_id=active_session_id,
            media_type=media_type,
        )
    except ResourceIdentificationTimeoutError:
        raise HTTPException(
            status_code=408,
            detail={
                "error": "Resource identification timed out",
                "code": "IDENTIFICATION_TIMEOUT",
                "design_image_id": request.design_image_id,
                "retry_available": True,
                "manual_input_available": True,
                "message": (
                    "Resource identification could not complete within the time limit. "
                    "You may retry the analysis or manually specify resources."
                ),
            },
        )
    except ResourceIdentificationError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Resource identification failed: {str(e)}",
        )

    # Generate a presigned URL for the design image
    design_presigned_url = await storage_service.get_presigned_url(image_url)

    return ResourceIdentifyResponse(
        design_image_id=result.design_image_id,
        design_image_url=design_presigned_url,
        resources=result.resources,
        analysis_timestamp=result.analysis_timestamp.isoformat(),
    )


@router.post("/{id}/manual", response_model=ManualResourceResponse)
async def manually_specify_resource(
    id: str,
    request: ManualResourceRequest,
    user_id: str = Depends(get_current_user),
):
    """Manually specify a resource for a design image.

    Used when automatic identification fails or produces low-confidence
    results (below 70%). Allows the user to specify the resource type
    from a predefined list of supported materials.

    Args:
        id: The design image ID to associate the resource with.
        request: The manual resource specification.

    Returns:
        The created resource entry alongside a confirmation message.

    Raises:
        HTTPException(404): If the design image is not found in the session.
        HTTPException(400): If measurement fields are invalid for the resource type.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()

    # Validate the user has an active session
    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    # Verify design exists in session
    session = await session_manager.get_session(user_id, active_session_id)
    design_item = None
    for item in session.items:
        if item.item_id == id:
            design_item = item
            break

    if design_item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Design image '{id}' not found in session.",
        )

    # Validate measurement fields based on resource type
    if request.type == ResourceType.METAL:
        if request.estimated_weight_grams is None:
            raise HTTPException(
                status_code=400,
                detail="estimated_weight_grams is required for metal resources.",
            )
        if request.estimated_weight_grams[0] > request.estimated_weight_grams[1]:
            raise HTTPException(
                status_code=400,
                detail="estimated_weight_grams min must be <= max.",
            )
    elif request.type in (ResourceType.GEMSTONE, ResourceType.DIAMOND):
        if request.estimated_carat is None:
            raise HTTPException(
                status_code=400,
                detail="estimated_carat is required for gemstone/diamond resources.",
            )
        if request.estimated_carat[0] > request.estimated_carat[1]:
            raise HTTPException(
                status_code=400,
                detail="estimated_carat min must be <= max.",
            )

    # Build the identified resource (manually specified = full confidence)
    resource = IdentifiedResource(
        name=request.name,
        type=request.type,
        confidence=1.0,
        estimated_weight_grams=request.estimated_weight_grams,
        estimated_carat=request.estimated_carat,
        is_unidentified=False,
    )

    return ManualResourceResponse(
        design_image_id=id,
        resource=resource,
        message=f"Resource '{request.name}' manually specified successfully.",
    )


# --- Helper functions ---


async def _download_image_from_s3(
    storage_service: S3StorageService, image_key: str
) -> bytes:
    """Download image bytes from S3 using the storage service's client.

    Args:
        storage_service: The S3StorageService instance.
        image_key: The S3 object key.

    Returns:
        Raw image bytes.
    """
    response = storage_service._s3_client.get_object(
        Bucket=storage_service._bucket_name,
        Key=image_key,
    )
    return response["Body"].read()


def _get_media_type_from_key(key: str) -> str:
    """Infer MIME type from an S3 key's file extension.

    Args:
        key: The S3 object key.

    Returns:
        The MIME type string.
    """
    key_lower = key.lower()
    if key_lower.endswith(".jpg") or key_lower.endswith(".jpeg"):
        return "image/jpeg"
    elif key_lower.endswith(".webp"):
        return "image/webp"
    return "image/png"
