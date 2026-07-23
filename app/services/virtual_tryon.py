"""Virtual try-on service for compositing jewelry onto user photos."""

import logging
from io import BytesIO
from typing import Optional

from fastapi import HTTPException
from PIL import Image

from app.config.settings import Settings
from app.models.session import SessionItem
from app.services.gemini_client import GeminiImageClient, GeminiServiceError, GeminiTimeoutError
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService
from app.services.validators import SUPPORTED_IMAGE_TYPES, validate_image_bytes

logger = logging.getLogger(__name__)

# Mapping of jewelry types to body parts and placement instructions
JEWELRY_PLACEMENT_MAP = {
    "necklace": {
        "body_part": "neck",
        "instruction": (
            "Place this necklace on the person's neck, maintaining realistic "
            "proportions and matching the lighting of the photo. The necklace "
            "should drape naturally around the neck and collarbone area."
        ),
    },
    "pendant": {
        "body_part": "neck",
        "instruction": (
            "Place this pendant on the person's neck/chest area, hanging naturally "
            "as if worn on a chain. Maintain realistic proportions and match the "
            "lighting and color temperature of the photo."
        ),
    },
    "ring": {
        "body_part": "finger",
        "instruction": (
            "Place this ring on the person's finger, maintaining realistic "
            "proportions and matching the lighting of the photo. The ring should "
            "fit naturally on the finger."
        ),
    },
    "earring": {
        "body_part": "ear",
        "instruction": (
            "Place this earring on the person's ear, maintaining realistic "
            "proportions and matching the lighting of the photo. The earring "
            "should hang naturally from the earlobe."
        ),
    },
    "ear_bali": {
        "body_part": "ear",
        "instruction": (
            "Place this ear bali on the person's ear, maintaining realistic "
            "proportions and matching the lighting of the photo. The bali "
            "should sit naturally on the ear."
        ),
    },
    "bangle": {
        "body_part": "wrist",
        "instruction": (
            "Place this bangle on the person's wrist, maintaining realistic "
            "proportions and matching the lighting of the photo. The bangle "
            "should encircle the wrist naturally."
        ),
    },
    "nose_ring": {
        "body_part": "nose",
        "instruction": (
            "Place this nose ring on the person's nose, maintaining realistic "
            "proportions and matching the lighting of the photo. The nose ring "
            "should sit naturally on the nostril."
        ),
    },
}

# Default placement for unrecognized jewelry types
DEFAULT_PLACEMENT = {
    "body_part": "body",
    "instruction": (
        "Place this jewelry piece on the person in the most appropriate position, "
        "maintaining realistic proportions and matching the lighting of the photo."
    ),
}


class VirtualTryOnService:
    """Service for generating virtual try-on composite images.

    Uses Google Gemini 2.0 Flash to composite selected jewelry designs
    onto user-provided single-person photos.
    """

    def __init__(
        self,
        settings: Settings,
        gemini_client: GeminiImageClient,
        storage_service: S3StorageService,
        session_manager: SessionManager,
    ):
        self._settings = settings
        self._gemini_client = gemini_client
        self._storage = storage_service
        self._session_manager = session_manager

    async def generate_tryon(
        self,
        jewelry_image_id: str,
        user_photo: Optional[bytes],
        reuse_photo: bool,
        user_id: str,
        session_id: str,
        content_type: str = "image/jpeg",
    ) -> dict:
        """Generate a virtual try-on composite image.

        Args:
            jewelry_image_id: The S3 key or session item_id of the jewelry design.
            user_photo: Raw bytes of the user's photo (None if reusing).
            reuse_photo: If True, retrieve previously uploaded photo from session.
            user_id: Authenticated user's ID.
            session_id: Current session ID.
            content_type: MIME type of the user photo.

        Returns:
            Dict with composite_image_url, original_photo_url,
            jewelry_type_detected, and placement_body_part.

        Raises:
            HTTPException: 400 for validation errors (multi-person, body part
                not detected, low resolution).
            HTTPException: 408 for Gemini timeout.
            HTTPException: 500 for unexpected service errors.
        """
        # Step 1: Get or validate the user photo
        photo_bytes, photo_s3_key = await self._resolve_user_photo(
            user_photo=user_photo,
            reuse_photo=reuse_photo,
            user_id=user_id,
            session_id=session_id,
            content_type=content_type,
        )

        # Step 2: Validate the user photo (resolution, single person check via format)
        self._validate_photo(photo_bytes, content_type)

        # Step 3: Retrieve the jewelry image from S3
        jewelry_bytes = await self._get_jewelry_image(
            jewelry_image_id, user_id, session_id
        )

        # Step 4: Detect jewelry type and get placement instruction
        jewelry_type, placement = self._detect_jewelry_type(jewelry_image_id)

        # Step 5: Construct the instruction prompt
        instruction = self._build_instruction(jewelry_type, placement)

        # Step 6: Call Gemini for compositing
        composite_bytes = await self._call_gemini(
            jewelry_bytes, photo_bytes, instruction
        )

        # Step 7: Upload composite image to S3
        composite_key = await self._storage.upload_image(
            user_id=user_id,
            category="tryon",
            image_bytes=composite_bytes,
            content_type="image/png",
        )

        # Step 8: Save try-on result to session
        from datetime import datetime, timezone

        tryon_item = SessionItem(
            item_id=composite_key.split("/")[-1].replace(".png", ""),
            item_type="tryon",
            image_url=composite_key,
            metadata={
                "jewelry_image_id": jewelry_image_id,
                "user_photo_key": photo_s3_key,
                "jewelry_type": jewelry_type,
                "body_part": placement["body_part"],
            },
            created_at=datetime.now(timezone.utc),
            is_selected=False,
            parent_id=None,
        )
        await self._session_manager.add_item(user_id, session_id, tryon_item)

        # Step 9: Build direct S3 URLs
        bucket = self._settings.s3_bucket_name
        region = self._settings.aws_region
        composite_url = f"https://{bucket}.s3.{region}.amazonaws.com/{composite_key}"
        original_photo_url = f"https://{bucket}.s3.{region}.amazonaws.com/{photo_s3_key}"

        return {
            "composite_image_url": composite_url,
            "original_photo_url": original_photo_url,
            "jewelry_type_detected": jewelry_type,
            "placement_body_part": placement["body_part"],
        }

    async def _resolve_user_photo(
        self,
        user_photo: Optional[bytes],
        reuse_photo: bool,
        user_id: str,
        session_id: str,
        content_type: str,
    ) -> tuple[bytes, str]:
        """Resolve the user photo either from upload or session reuse.

        Returns:
            Tuple of (photo_bytes, s3_key).

        Raises:
            HTTPException: 400 if reuse_photo is True but no photo found in session.
            HTTPException: 400 if neither photo nor reuse_photo is provided.
        """
        if reuse_photo:
            # Retrieve previously uploaded photo from session
            photo_key = await self._find_previous_photo(user_id, session_id)
            if not photo_key:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "NO_PREVIOUS_PHOTO",
                            "message": "No previously uploaded photo found in this session.",
                            "details": {
                                "field": "reuse_photo",
                                "reason": (
                                    "You requested to reuse a previously uploaded photo, "
                                    "but no photo has been uploaded in this session yet."
                                ),
                                "suggestion": "Please upload a new photo for virtual try-on.",
                            },
                        }
                    },
                )
            # Download the photo from S3
            photo_bytes = await self._download_from_s3(photo_key)
            return photo_bytes, photo_key

        if user_photo is None:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "MISSING_PHOTO",
                        "message": "A user photo is required for virtual try-on.",
                        "details": {
                            "field": "user_photo",
                            "reason": "No photo was provided and reuse_photo is not enabled.",
                            "suggestion": (
                                "Please upload a photo or set reuse_photo=True "
                                "to use a previously uploaded photo."
                            ),
                        },
                    }
                },
            )

        # Validate format and resolution before uploading
        validate_image_bytes(user_photo, content_type, min_resolution=(500, 500))

        # Upload the new photo to S3
        photo_key = await self._storage.upload_image(
            user_id=user_id,
            category="tryon",
            image_bytes=user_photo,
            content_type=content_type,
        )

        # Save photo reference in session for future reuse
        from datetime import datetime, timezone

        photo_item = SessionItem(
            item_id=photo_key.split("/")[-1].split(".")[0],
            item_type="tryon_photo",
            image_url=photo_key,
            metadata={"content_type": content_type, "is_user_photo": True},
            created_at=datetime.now(timezone.utc),
            is_selected=False,
            parent_id=None,
        )
        await self._session_manager.add_item(user_id, session_id, photo_item)

        return user_photo, photo_key

    def _validate_photo(self, photo_bytes: bytes, content_type: str) -> None:
        """Validate the user photo for format and resolution.

        Note: Multi-person detection is handled post-Gemini response since
        we use the AI model's response to determine if multiple people exist.

        Args:
            photo_bytes: Raw photo bytes.
            content_type: MIME type of the photo.

        Raises:
            HTTPException: 415 for unsupported format.
            HTTPException: 400 for resolution below 500×500.
        """
        validate_image_bytes(photo_bytes, content_type, min_resolution=(500, 500))

    async def _find_previous_photo(
        self, user_id: str, session_id: str
    ) -> Optional[str]:
        """Find the most recently uploaded user photo in the session.

        Returns:
            The S3 key of the photo, or None if no photo found.
        """
        try:
            session = await self._session_manager.get_session(user_id, session_id)
        except HTTPException:
            return None

        # Look for tryon_photo items in reverse order (most recent first)
        for item in reversed(session.items):
            if item.item_type == "tryon_photo":
                return item.image_url
            # Also check tryon items for user_photo_key in metadata
            if item.item_type == "tryon" and item.metadata.get("user_photo_key"):
                return item.metadata["user_photo_key"]

        return None

    async def _get_jewelry_image(
        self, jewelry_image_id: str, user_id: str, session_id: str
    ) -> bytes:
        """Retrieve jewelry image bytes from S3.

        The jewelry_image_id can be a direct S3 key or a session item_id.

        Args:
            jewelry_image_id: S3 key or session item ID for the jewelry image.
            user_id: The user's ID.
            session_id: The current session ID.

        Returns:
            Raw bytes of the jewelry image.

        Raises:
            HTTPException: 404 if jewelry image not found.
        """
        # First try as a direct S3 key (if it looks like a path)
        s3_key = jewelry_image_id
        if "/" not in jewelry_image_id:
            # It's likely a session item_id; look it up in session
            try:
                session = await self._session_manager.get_session(user_id, session_id)
                for item in session.items:
                    if item.item_id == jewelry_image_id:
                        s3_key = item.image_url
                        break
                else:
                    raise HTTPException(
                        status_code=404,
                        detail={
                            "error": {
                                "code": "JEWELRY_NOT_FOUND",
                                "message": f"Jewelry design '{jewelry_image_id}' not found.",
                                "details": {
                                    "field": "jewelry_image_id",
                                    "reason": "The specified jewelry design could not be found in your session.",
                                    "suggestion": "Please select a valid jewelry design from your session.",
                                },
                            }
                        },
                    )
            except HTTPException as e:
                if e.status_code == 410:
                    raise
                raise

        return await self._download_from_s3(s3_key)

    async def _download_from_s3(self, key: str) -> bytes:
        """Download image bytes from S3.

        Args:
            key: The S3 object key.

        Returns:
            Raw bytes of the image.

        Raises:
            HTTPException: 404 if the object doesn't exist.
        """
        import boto3

        try:
            s3_client = boto3.client(
                "s3",
                region_name=self._settings.aws_region,
                aws_access_key_id=self._settings.aws_access_key_id or None,
                aws_secret_access_key=self._settings.aws_secret_access_key or None,
            )
            response = s3_client.get_object(
                Bucket=self._settings.s3_bucket_name,
                Key=key,
            )
            return response["Body"].read()
        except Exception as e:
            logger.error(f"Failed to download image from S3: {key}, error: {e}")
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "IMAGE_NOT_FOUND",
                        "message": "The requested image could not be retrieved.",
                        "details": {
                            "field": "image",
                            "reason": f"Could not download image with key '{key}' from storage.",
                            "suggestion": "Please ensure the image ID is correct and try again.",
                        },
                    }
                },
            )

    def _detect_jewelry_type(self, jewelry_image_id: str) -> tuple[str, dict]:
        """Detect jewelry type from the image ID or metadata.

        Uses naming conventions in the S3 key to infer type. Falls back to
        a generic 'necklace' type as the most common jewelry type.
        Checks longer/more-specific type names first to avoid false matches
        (e.g., "earring" before "ring").

        Args:
            jewelry_image_id: The S3 key or item ID.

        Returns:
            Tuple of (jewelry_type_string, placement_dict).
        """
        key_lower = jewelry_image_id.lower()

        # Sort by key length descending so more-specific types match first
        # (e.g., "earring" and "nose_ring" before "ring")
        sorted_types = sorted(
            JEWELRY_PLACEMENT_MAP.items(), key=lambda x: len(x[0]), reverse=True
        )

        for jewelry_type, placement in sorted_types:
            if jewelry_type in key_lower:
                return jewelry_type, placement

        # Default to necklace if type cannot be determined from key
        return "necklace", JEWELRY_PLACEMENT_MAP["necklace"]

    def _build_instruction(self, jewelry_type: str, placement: dict) -> str:
        """Build the Gemini instruction prompt for try-on compositing.

        Args:
            jewelry_type: The detected jewelry type string.
            placement: The placement dict with body_part and instruction.

        Returns:
            The full instruction string for Gemini.
        """
        base_instruction = placement["instruction"]
        return (
            f"{base_instruction} "
            f"Ensure the jewelry looks naturally worn and blends seamlessly with "
            f"the photo. Scale the {jewelry_type} proportionally to the person's "
            f"{placement['body_part']}. Match the color temperature and lighting "
            f"of the jewelry to the photo. The result should look like a natural "
            f"photograph, not a digital overlay. "
            f"IMPORTANT: This photo must contain exactly one person. If you detect "
            f"multiple people, respond with the text 'MULTIPLE_PEOPLE_DETECTED' only. "
            f"If you cannot detect the {placement['body_part']} clearly, respond with "
            f"the text 'BODY_PART_NOT_DETECTED:{placement['body_part']}' only."
        )

    async def _call_gemini(
        self,
        jewelry_bytes: bytes,
        photo_bytes: bytes,
        instruction: str,
    ) -> bytes:
        """Call Gemini to generate the try-on composite.

        Handles error detection in the response for multi-person and
        body part detection failures.

        Args:
            jewelry_bytes: Raw bytes of the jewelry image.
            photo_bytes: Raw bytes of the user photo.
            instruction: The compositing instruction prompt.

        Returns:
            Raw bytes of the composite image.

        Raises:
            HTTPException: 400 for multi-person or body part issues.
            HTTPException: 408 for timeout.
            HTTPException: 500 for unexpected errors.
        """
        try:
            result = self._gemini_client.generate_tryon(
                jewelry_image=jewelry_bytes,
                user_photo=photo_bytes,
                instruction=instruction,
            )
        except GeminiTimeoutError:
            raise HTTPException(
                status_code=408,
                detail={
                    "error": {
                        "code": "TRYON_TIMEOUT",
                        "message": "Virtual try-on generation timed out.",
                        "details": {
                            "field": "request",
                            "reason": (
                                f"The try-on generation exceeded the "
                                f"{self._settings.gemini_timeout}s timeout."
                            ),
                            "suggestion": "Please retry. The service may be temporarily overloaded.",
                        },
                    }
                },
            )
        except GeminiServiceError as e:
            error_msg = str(e)
            # Check if Gemini returned text indicating multiple people
            if "MULTIPLE_PEOPLE_DETECTED" in error_msg:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "MULTIPLE_PEOPLE",
                            "message": "Multiple people detected in the photo.",
                            "details": {
                                "field": "user_photo",
                                "reason": (
                                    "The uploaded photo contains more than one person. "
                                    "Virtual try-on supports only single-person photos."
                                ),
                                "suggestion": (
                                    "Please crop the photo to contain only a single "
                                    "person and re-upload."
                                ),
                            },
                        }
                    },
                )
            if "BODY_PART_NOT_DETECTED" in error_msg:
                # Extract the body part name from the error
                body_part = "body area"
                if ":" in error_msg:
                    parts = error_msg.split("BODY_PART_NOT_DETECTED:")
                    if len(parts) > 1:
                        body_part = parts[1].strip().strip("'\"")
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "BODY_PART_NOT_DETECTED",
                            "message": f"Could not detect the {body_part} in the photo.",
                            "details": {
                                "field": "user_photo",
                                "reason": (
                                    f"The {body_part} could not be clearly detected "
                                    f"in the uploaded photo for jewelry placement."
                                ),
                                "suggestion": (
                                    f"Please upload a photo where the {body_part} area "
                                    f"is unobstructed and fully visible."
                                ),
                            },
                        }
                    },
                )
            # Generic service error
            raise HTTPException(
                status_code=500,
                detail={
                    "error": {
                        "code": "TRYON_SERVICE_ERROR",
                        "message": "An error occurred during virtual try-on generation.",
                        "details": {
                            "field": "request",
                            "reason": str(e),
                            "suggestion": "Please retry. If the problem persists, try a different photo.",
                        },
                    }
                },
            )

        # Check if the result bytes might be a text response indicating an error
        # (Gemini may return text instead of an image in error cases)
        try:
            text_response = result.decode("utf-8")
            if "MULTIPLE_PEOPLE_DETECTED" in text_response:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "MULTIPLE_PEOPLE",
                            "message": "Multiple people detected in the photo.",
                            "details": {
                                "field": "user_photo",
                                "reason": (
                                    "The uploaded photo contains more than one person. "
                                    "Virtual try-on supports only single-person photos."
                                ),
                                "suggestion": (
                                    "Please crop the photo to contain only a single "
                                    "person and re-upload."
                                ),
                            },
                        }
                    },
                )
            if "BODY_PART_NOT_DETECTED" in text_response:
                body_part = "body area"
                if ":" in text_response:
                    parts = text_response.split("BODY_PART_NOT_DETECTED:")
                    if len(parts) > 1:
                        body_part = parts[1].strip().strip("'\"")
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "BODY_PART_NOT_DETECTED",
                            "message": f"Could not detect the {body_part} in the photo.",
                            "details": {
                                "field": "user_photo",
                                "reason": (
                                    f"The {body_part} could not be clearly detected "
                                    f"in the uploaded photo for jewelry placement."
                                ),
                                "suggestion": (
                                    f"Please upload a photo where the {body_part} area "
                                    f"is unobstructed and fully visible."
                                ),
                            },
                        }
                    },
                )
        except UnicodeDecodeError:
            # Not text - it's binary image data, which is what we want
            pass

        return result
