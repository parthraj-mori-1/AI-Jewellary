"""Material customization service for applying material changes to jewelry designs."""

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.config.settings import Settings, get_settings
from app.models.enums import MaterialType
from app.models.material import MaterialChangeResponse
from app.models.session import SessionItem
from app.services.bedrock_client import (
    BedrockContentFilterError,
    BedrockImageClient,
    BedrockServiceError,
    BedrockTimeoutError,
)
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService

logger = logging.getLogger(__name__)


# Human-readable display names for materials
MATERIAL_DISPLAY_NAMES: dict[MaterialType, str] = {
    MaterialType.YELLOW_GOLD: "yellow gold",
    MaterialType.WHITE_GOLD: "white gold",
    MaterialType.ROSE_GOLD: "rose gold",
    MaterialType.SILVER: "silver",
    MaterialType.PLATINUM: "platinum",
}


class MaterialCustomizationError(Exception):
    """Raised when material customization fails."""

    def __init__(self, message: str, alternatives: list[MaterialType]):
        super().__init__(message)
        self.message = message
        self.alternatives = alternatives


class MaterialCustomizerService:
    """Service for applying material changes to jewelry design images.

    Uses Bedrock Stable Image Control Structure model to re-render a design
    with a different material surface while preserving geometric shape and
    proportions.
    """

    def __init__(
        self,
        storage_service: S3StorageService,
        session_manager: SessionManager,
        bedrock_client: Optional[BedrockImageClient] = None,
        settings: Optional[Settings] = None,
    ):
        self._storage = storage_service
        self._session_manager = session_manager
        self._bedrock = bedrock_client or BedrockImageClient()
        self._settings = settings or get_settings()

    def _build_material_prompt(self, target_material: MaterialType) -> str:
        """Construct a surface-only material transformation prompt.

        Args:
            target_material: The desired material to apply.

        Returns:
            A prompt string that instructs the model to change only
            surface appearance while preserving structural details.
        """
        material_name = MATERIAL_DISPLAY_NAMES[target_material]
        return (
            f"Change the jewelry material to {material_name}. "
            f"Keep the exact same design shape, proportions, and structural details. "
            f"Only change the surface appearance (color, reflectivity, texture) "
            f"to match {material_name}."
        )

    def _get_alternative_materials(
        self, excluded_material: MaterialType
    ) -> list[MaterialType]:
        """Get at least 2 alternative materials, excluding the requested one.

        Args:
            excluded_material: The material that failed and should be excluded.

        Returns:
            A list of at least 2 alternative MaterialType values.
        """
        all_materials = list(MaterialType)
        alternatives = [m for m in all_materials if m != excluded_material]
        # Always return at least 2 alternatives
        return alternatives[:max(2, len(alternatives))]

    async def _get_image_from_s3(self, image_key: str) -> bytes:
        """Retrieve image bytes from S3 using the storage service's client.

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
            raise ValueError(
                f"Failed to retrieve image from S3: {image_key}. Error: {str(e)}"
            )

    async def _get_version_history(
        self, user_id: str, session_id: str, design_image_id: str
    ) -> list[str]:
        """Build the complete version history for a design (append-only).

        Traverses parent_id references to build the full chain from
        original design through all material changes.

        Args:
            user_id: The authenticated user's ID.
            session_id: The current session ID.
            design_image_id: The current design's item ID.

        Returns:
            List of image IDs in chronological order (original first).
        """
        session = await self._session_manager.get_session(user_id, session_id)

        # Build a lookup map of item_id -> SessionItem
        items_map: dict[str, SessionItem] = {
            item.item_id: item for item in session.items
        }

        # Walk backwards from design_image_id through parent_id chain
        history: list[str] = []
        current_id: Optional[str] = design_image_id

        while current_id and current_id in items_map:
            history.append(current_id)
            current_item = items_map[current_id]
            current_id = current_item.parent_id

        # Reverse to get chronological order (original first)
        history.reverse()
        return history

    async def apply_material(
        self,
        design_image_id: str,
        target_material: MaterialType,
        user_id: str,
        session_id: str,
    ) -> MaterialChangeResponse:
        """Apply a material change to an existing jewelry design.

        Retrieves the original design from S3, invokes Bedrock with a
        material-specific prompt to generate a surface-only variation,
        uploads the result, and maintains version history.

        Args:
            design_image_id: The session item ID of the source design image.
            target_material: The material to apply to the design.
            user_id: The authenticated user's ID.
            session_id: The current session ID.

        Returns:
            MaterialChangeResponse with new image details and version history.

        Raises:
            MaterialCustomizationError: If material application fails,
                includes 2+ alternative materials.
            ValueError: If the source design image cannot be found.
        """
        # 1. Get the source design item from session to find its S3 key
        session = await self._session_manager.get_session(user_id, session_id)
        source_item: Optional[SessionItem] = None
        for item in session.items:
            if item.item_id == design_image_id:
                source_item = item
                break

        if source_item is None:
            raise ValueError(
                f"Design image '{design_image_id}' not found in session."
            )

        # The image_url stores the S3 key
        image_key = source_item.image_url

        # 2. Retrieve the image bytes from S3
        image_bytes = await self._get_image_from_s3(image_key)

        # 3. Build prompt and invoke Bedrock Structure model (high control_strength
        # to preserve design shape while only changing surface material)
        prompt = self._build_material_prompt(target_material)

        try:
            new_image_bytes = self._bedrock.generate_from_structure(
                prompt=prompt,
                image=image_bytes,
                control_strength=0.85,  # Higher control = keep more structure
            )
        except (BedrockTimeoutError, BedrockContentFilterError, BedrockServiceError) as e:
            alternatives = self._get_alternative_materials(target_material)
            logger.warning(
                "Material customization failed for %s on design %s: %s",
                target_material.value,
                design_image_id,
                str(e),
            )
            raise MaterialCustomizationError(
                message=(
                    f"Failed to apply {MATERIAL_DISPLAY_NAMES[target_material]} "
                    f"to the design. {str(e)}"
                ),
                alternatives=alternatives,
            )

        if not new_image_bytes:
            alternatives = self._get_alternative_materials(target_material)
            raise MaterialCustomizationError(
                message=(
                    f"Failed to generate {MATERIAL_DISPLAY_NAMES[target_material]} "
                    f"variation. No image returned."
                ),
                alternatives=alternatives,
            )

        # 4. Upload the generated image to S3
        new_image_key = await self._storage.upload_image(
            user_id=user_id,
            category="materials",
            image_bytes=new_image_bytes,
            content_type="image/png",
        )

        # 5. Build direct S3 URL (no presigned)
        bucket = self._settings.s3_bucket_name
        region = self._settings.aws_region
        new_image_url = f"https://{bucket}.s3.{region}.amazonaws.com/{new_image_key}"

        # 6. Save to session with parent_id reference
        new_item_id = str(uuid.uuid4())
        new_session_item = SessionItem(
            item_id=new_item_id,
            item_type="material_change",
            image_url=new_image_key,
            metadata={
                "material_applied": target_material.value,
                "source_design_id": design_image_id,
            },
            created_at=datetime.now(timezone.utc),
            is_selected=False,
            parent_id=design_image_id,
        )

        await self._session_manager.add_item(user_id, session_id, new_session_item)

        # 7. Build version history (append-only: original + all material changes)
        version_history = await self._get_version_history(
            user_id, session_id, new_item_id
        )

        return MaterialChangeResponse(
            original_image_id=design_image_id,
            new_image_id=new_item_id,
            new_image_url=new_image_url,
            material_applied=target_material,
            version_history=version_history,
        )
