"""Design generator service for creating jewelry design images via Bedrock."""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Optional

from app.config.settings import get_settings
from app.models.design import DesignImage
from app.models.session import SessionItem
from app.services.bedrock_client import BedrockImageClient
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService

logger = logging.getLogger(__name__)


def _build_s3_url(bucket: str, region: str, key: str) -> str:
    """Build a direct S3 object URL (public access or via bucket policy)."""
    return f"https://{bucket}.s3.{region}.amazonaws.com/{key}"


class DesignGeneratorService:
    """Service for generating jewelry designs using AWS Bedrock Stability AI models.

    Generates 2 images, uploads to S3, and returns direct S3 URLs.
    """

    def __init__(
        self,
        bedrock_client: BedrockImageClient,
        storage_service: S3StorageService,
        session_manager: SessionManager,
    ) -> None:
        self._bedrock_client = bedrock_client
        self._storage_service = storage_service
        self._session_manager = session_manager
        self._settings = get_settings()

    async def generate_designs(
        self,
        user_id: str,
        session_id: str,
        text_prompt: str,
        image: Optional[bytes] = None,
    ) -> list[DesignImage]:
        """Generate 2 jewelry design images.

        Args:
            user_id: The authenticated user's ID.
            session_id: The current design session ID.
            text_prompt: Text description (10-1000 chars).
            image: Optional raw image bytes for sketch-based generation.

        Returns:
            List of DesignImage objects with direct S3 URLs.
        """
        logger.info(
            "Generating designs: mode=%s, user_id=%s",
            "structure" if image else "text-to-image",
            user_id,
        )

        # Generate images
        if image is not None:
            generated_images = self._generate_from_structure(text_prompt, image)
        else:
            generated_images = self._bedrock_client.generate_from_text(
                prompt=text_prompt, num_images=2
            )

        # Upload to S3 and build response
        bucket = self._settings.s3_bucket_name
        region = self._settings.aws_region
        design_images: list[DesignImage] = []

        for image_bytes in generated_images:
            image_id = str(uuid.uuid4())
            now = datetime.now(timezone.utc)

            # Upload image to S3
            image_key = await self._storage_service.upload_image(
                user_id=user_id,
                category="designs",
                image_bytes=image_bytes,
                content_type="image/png",
            )

            # Build direct S3 URL (no presigned)
            image_url = _build_s3_url(bucket, region, image_key)

            # Save to session
            session_item = SessionItem(
                item_id=image_id,
                item_type="design",
                image_url=image_key,
                metadata={
                    "text_prompt": text_prompt,
                    "mode": "structure" if image else "text-to-image",
                    "has_source_image": image is not None,
                },
                created_at=now,
                is_selected=False,
                parent_id=None,
            )
            await self._session_manager.add_item(user_id, session_id, session_item)

            # Build response object
            design_image = DesignImage(
                image_id=image_id,
                url=image_url,
                thumbnail_url=image_url,  # Same URL for now
                created_at=now,
            )
            design_images.append(design_image)

        logger.info("Generated %d designs for user_id=%s", len(design_images), user_id)
        return design_images

    def _generate_from_structure(self, prompt: str, image: bytes) -> list[bytes]:
        """Generate 2 images using structure model concurrently."""
        results: list[bytes] = []

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self._bedrock_client.generate_from_structure,
                    prompt, image, 0.7,
                )
                for _ in range(2)
            ]
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except Exception as e:
                    logger.warning("Structure generation failed: %s", e)

        return results
