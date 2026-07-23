"""Accessory matcher service for generating matching jewelry accessories."""

import base64
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Optional

from fastapi import UploadFile

from app.config.settings import Settings, get_settings
from app.models.design import DesignImage
from app.models.enums import AccessoryType
from app.services.bedrock_client import (
    BedrockImageClient,
    BedrockContentFilterError,
    BedrockServiceError,
    BedrockTimeoutError,
)
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService

logger = logging.getLogger(__name__)


class StyleIdentificationError(Exception):
    """Raised when the system cannot identify the style of the source jewelry."""

    pass


class AccessoryMatcherService:
    """Service for generating matching accessories based on a source jewelry piece.

    Supports three source modes:
    - Session image: Use a previously generated/uploaded image from the session
    - Direct upload: Accept a new image upload from the user
    - Sample gallery: Use a pre-loaded sample image

    Uses Stability AI models via Bedrock:
    - Text-to-image (Stable Image Ultra): When no source image provided, generates
      accessories from style description alone.
    - Structure control (Stable Image Control): When source image is provided, uses
      low control_strength (0.4) for creative freedom while matching style.
    """

    # Maximum retries allowed for style identification failures
    MAX_STYLE_RETRIES = 3

    # Type-specific prompt templates for accessory generation
    ACCESSORY_PROMPTS: dict[AccessoryType, str] = {
        AccessoryType.RING: (
            "Generate a matching ring accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
        AccessoryType.NOSE_RING: (
            "Generate a matching nose ring accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
        AccessoryType.EAR_BALI: (
            "Generate a matching ear bali accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
        AccessoryType.BANGLE: (
            "Generate a matching bangle accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
        AccessoryType.NECKLACE: (
            "Generate a matching necklace accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
        AccessoryType.PENDANT: (
            "Generate a matching pendant accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
        AccessoryType.EARRING: (
            "Generate a matching earring accessory that complements this jewelry piece. "
            "Maintain the same design motifs, metal type, and gem style."
        ),
    }

    def __init__(
        self,
        settings: Optional[Settings] = None,
        storage: Optional[S3StorageService] = None,
        session_manager: Optional[SessionManager] = None,
        bedrock_client: Optional[BedrockImageClient] = None,
    ):
        self._settings = settings or get_settings()
        self._storage = storage or S3StorageService(self._settings)
        self._session_manager = session_manager or SessionManager(self._settings)
        self._bedrock_client = bedrock_client or BedrockImageClient()

    async def match_accessories(
        self,
        source_image_id: Optional[str],
        source_upload: Optional[UploadFile],
        sample_id: Optional[str],
        accessory_types: list[AccessoryType],
        user_id: str,
        session_id: str,
    ) -> dict[AccessoryType, list[DesignImage]]:
        """Generate matching accessories for a source jewelry piece.

        Accepts the source from one of three inputs:
        1. source_image_id: An image already in the user's session
        2. source_upload: A directly uploaded image file
        3. sample_id: A pre-loaded sample gallery image ID

        Args:
            source_image_id: S3 key of an image from the session.
            source_upload: A directly uploaded image file.
            sample_id: ID of a sample gallery image.
            accessory_types: List of accessory types to generate matches for.
            user_id: The authenticated user's ID.
            session_id: The current design session ID.

        Returns:
            Dictionary mapping each requested AccessoryType to a list of
            at least 2 DesignImage objects.

        Raises:
            ValueError: If no valid source is provided or source cannot be resolved.
            StyleIdentificationError: If style cannot be identified after max retries.
        """
        # Resolve the source image to raw bytes
        source_image_bytes = await self._resolve_source_image(
            source_image_id=source_image_id,
            source_upload=source_upload,
            sample_id=sample_id,
            user_id=user_id,
            session_id=session_id,
        )

        # Generate matching accessories for each requested type
        matches: dict[AccessoryType, list[DesignImage]] = {}

        for accessory_type in accessory_types:
            design_images = await self._generate_for_type(
                source_image_bytes=source_image_bytes,
                accessory_type=accessory_type,
                user_id=user_id,
                session_id=session_id,
            )
            matches[accessory_type] = design_images

        return matches

    async def _resolve_source_image(
        self,
        source_image_id: Optional[str],
        source_upload: Optional[UploadFile],
        sample_id: Optional[str],
        user_id: str,
        session_id: str,
    ) -> Optional[bytes]:
        """Resolve the source image from one of the three input modes.

        Priority order: source_image_id > source_upload > sample_id

        Returns:
            Raw image bytes of the source image, or None if no source provided
            (text-only generation will be used).

        Raises:
            ValueError: If no valid source is provided or cannot be resolved.
        """
        if source_image_id:
            return await self._get_session_image_bytes(source_image_id)
        elif source_upload:
            return await self._get_upload_image_bytes(source_upload, user_id)
        elif sample_id:
            return await self._get_sample_image_bytes(sample_id)
        else:
            raise ValueError(
                "No source image provided. Please provide a session image ID, "
                "upload an image, or select a sample from the gallery."
            )

    async def _get_session_image_bytes(self, image_key: str) -> bytes:
        """Retrieve an image from S3 by key and return as raw bytes.

        Args:
            image_key: The S3 object key for the image.

        Returns:
            Raw image bytes.

        Raises:
            ValueError: If the image cannot be retrieved.
        """
        try:
            response = self._storage._s3_client.get_object(
                Bucket=self._storage._bucket_name,
                Key=image_key,
            )
            return response["Body"].read()
        except Exception as e:
            logger.error("Failed to retrieve session image '%s': %s", image_key, str(e))
            raise ValueError(
                f"Could not retrieve session image '{image_key}'. "
                "Please ensure the image exists in your session."
            ) from e

    async def _get_upload_image_bytes(
        self, upload: UploadFile, user_id: str
    ) -> bytes:
        """Read uploaded file and return as raw bytes, also storing in S3.

        Args:
            upload: The uploaded file.
            user_id: The user ID for S3 path organization.

        Returns:
            Raw image bytes.

        Raises:
            ValueError: If the upload cannot be read.
        """
        try:
            image_bytes = await upload.read()
            # Upload to S3 for session persistence
            await self._storage.upload_image(
                user_id=user_id,
                category="uploads",
                image_bytes=image_bytes,
                content_type=upload.content_type or "image/png",
            )
            return image_bytes
        except Exception as e:
            logger.error("Failed to process uploaded image: %s", str(e))
            raise ValueError(
                "Could not process the uploaded image. Please try again."
            ) from e

    async def _get_sample_image_bytes(self, sample_id: str) -> bytes:
        """Retrieve a sample gallery image by ID and return as raw bytes.

        Args:
            sample_id: The sample image ID (filename stem, e.g. "necklace_01").

        Returns:
            Raw image bytes.

        Raises:
            ValueError: If the sample cannot be found or retrieved.
        """
        # Sample images are stored under samples/ prefix
        # Try common extensions
        extensions = ["jpg", "jpeg", "png", "webp"]
        image_bytes = None

        for ext in extensions:
            key = f"samples/{sample_id}.{ext}"
            try:
                response = self._storage._s3_client.get_object(
                    Bucket=self._storage._bucket_name,
                    Key=key,
                )
                image_bytes = response["Body"].read()
                break
            except Exception:
                continue

        if image_bytes is None:
            raise ValueError(
                f"Sample image '{sample_id}' not found in the gallery. "
                "Please select a valid sample."
            )

        return image_bytes

    async def _generate_for_type(
        self,
        source_image_bytes: Optional[bytes],
        accessory_type: AccessoryType,
        user_id: str,
        session_id: str,
    ) -> list[DesignImage]:
        """Generate matching accessory images for a specific type.

        When source image is provided, uses Stable Image Control Structure
        with low control_strength (0.4) for creative freedom while maintaining
        style coherence. When no source image, uses text-to-image generation.

        Implements retry logic: up to 3 retries on style identification failure,
        terminal error on 4th attempt.

        Args:
            source_image_bytes: Raw bytes of the source image, or None.
            accessory_type: The type of accessory to generate.
            user_id: The authenticated user's ID.
            session_id: The current session ID.

        Returns:
            List of at least 2 DesignImage objects.

        Raises:
            StyleIdentificationError: After 4 failed attempts (3 retries exhausted).
        """
        prompt = self.ACCESSORY_PROMPTS[accessory_type]
        attempt = 0
        max_attempts = self.MAX_STYLE_RETRIES + 1  # 3 retries + initial attempt = 4

        while attempt < max_attempts:
            attempt += 1
            try:
                if source_image_bytes is not None:
                    # Use structure model with low control_strength for creative freedom
                    generated_images = self._generate_structure_batch(
                        prompt=prompt,
                        image=source_image_bytes,
                        num_images=2,
                        control_strength=0.4,
                    )
                else:
                    # Use text-to-image generation
                    generated_images = self._bedrock_client.generate_from_text(
                        prompt=prompt, num_images=2
                    )

                # Upload generated images to S3 and create DesignImage objects
                design_images: list[DesignImage] = []
                for image_bytes in generated_images:
                    # Upload full image and thumbnail
                    image_key, thumbnail_key = (
                        await self._storage.upload_with_thumbnail(
                            user_id=user_id,
                            category="accessories",
                            image_bytes=image_bytes,
                            content_type="image/png",
                        )
                    )

                    # Build direct S3 URLs
                    from app.config.settings import get_settings as _get_settings
                    _s = _get_settings()
                    image_url = f"https://{_s.s3_bucket_name}.s3.{_s.aws_region}.amazonaws.com/{image_key}"
                    thumbnail_url = f"https://{_s.s3_bucket_name}.s3.{_s.aws_region}.amazonaws.com/{thumbnail_key}"

                    now = datetime.now(timezone.utc)
                    image_id = str(uuid.uuid4())

                    design_image = DesignImage(
                        image_id=image_id,
                        url=image_url,
                        thumbnail_url=thumbnail_url,
                        created_at=now,
                    )
                    design_images.append(design_image)

                    # Save to session
                    from app.models.session import SessionItem

                    session_item = SessionItem(
                        item_id=image_id,
                        item_type="accessory_match",
                        image_url=image_url,
                        metadata={
                            "accessory_type": accessory_type.value,
                            "s3_key": image_key,
                            "thumbnail_key": thumbnail_key,
                        },
                        created_at=now,
                        is_selected=False,
                        parent_id=None,
                    )
                    await self._session_manager.add_item(
                        user_id=user_id,
                        session_id=session_id,
                        item=session_item,
                    )

                # Ensure we have at least 2 images
                if len(design_images) >= 2:
                    return design_images

                # If fewer than 2 returned, this counts as a style failure
                logger.warning(
                    "Fewer than 2 images generated for %s on attempt %d",
                    accessory_type.value,
                    attempt,
                )

            except BedrockContentFilterError as e:
                # Content filter suggests style could not be identified properly
                logger.warning(
                    "Style identification failed for %s (attempt %d/%d): %s",
                    accessory_type.value,
                    attempt,
                    max_attempts,
                    str(e),
                )
            except (BedrockTimeoutError, BedrockServiceError) as e:
                # Timeout or service error - counts as a style identification failure
                logger.warning(
                    "Bedrock error for %s (attempt %d/%d): %s",
                    accessory_type.value,
                    attempt,
                    max_attempts,
                    str(e),
                )

        # All retries exhausted - raise terminal error
        raise StyleIdentificationError(
            f"Could not identify the style of the source jewelry after "
            f"{max_attempts} attempts for accessory type '{accessory_type.value}'. "
            f"Please provide a clearer image or add a text description of the piece."
        )

    def _generate_structure_batch(
        self,
        prompt: str,
        image: bytes,
        num_images: int,
        control_strength: float,
    ) -> list[bytes]:
        """Generate multiple images using the structure model concurrently.

        Args:
            prompt: Text prompt for generation.
            image: Source image bytes.
            num_images: Number of images to generate.
            control_strength: How strongly to preserve structure.

        Returns:
            List of raw image bytes.
        """
        results: list[bytes] = []

        with ThreadPoolExecutor(max_workers=min(num_images, 4)) as executor:
            futures = [
                executor.submit(
                    self._bedrock_client.generate_from_structure,
                    prompt,
                    image,
                    control_strength,
                )
                for _ in range(num_images)
            ]
            for future in as_completed(futures):
                results.append(future.result())

        return results
