"""Unit tests for the VirtualTryOnService."""

import io
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from PIL import Image

from app.config.settings import Settings
from app.models.session import Session, SessionItem
from app.services.gemini_client import GeminiImageClient, GeminiServiceError, GeminiTimeoutError
from app.services.session_manager import SessionManager
from app.services.storage import S3StorageService
from app.services.virtual_tryon import VirtualTryOnService, JEWELRY_PLACEMENT_MAP


def _create_test_image(width: int = 600, height: int = 600, fmt: str = "JPEG") -> bytes:
    """Create a test image in memory with given dimensions."""
    img = Image.new("RGB", (width, height), color="blue")
    buffer = io.BytesIO()
    img.save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture
def settings():
    """Create test settings."""
    return Settings(
        aws_region="us-east-1",
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
        s3_bucket_name="test-bucket",
        gemini_api_key="test-gemini-key",
        gemini_timeout=20,
    )


@pytest.fixture
def mock_gemini_client():
    """Create a mock Gemini client."""
    client = MagicMock(spec=GeminiImageClient)
    # Return valid PNG image bytes by default
    client.generate_tryon.return_value = _create_test_image(512, 512, "PNG")
    return client


@pytest.fixture
def mock_storage(settings):
    """Create a mock S3 storage service."""
    storage = MagicMock(spec=S3StorageService)
    storage.upload_image = AsyncMock(return_value="users/test-user/tryon/test-uuid.png")
    storage.get_presigned_url = AsyncMock(return_value="https://s3.example.com/presigned-url")
    return storage


@pytest.fixture
def mock_session_manager(settings):
    """Create a mock session manager."""
    manager = MagicMock(spec=SessionManager)
    manager.add_item = AsyncMock()
    manager.get_session = AsyncMock(
        return_value=Session(
            user_id="test-user",
            items=[],
            created_at=datetime.now(timezone.utc),
            ttl=int(datetime.now(timezone.utc).timestamp()) + 86400,
            branches={},
        )
    )
    return manager


@pytest.fixture
def service(settings, mock_gemini_client, mock_storage, mock_session_manager):
    """Create VirtualTryOnService with mocked dependencies."""
    return VirtualTryOnService(
        settings=settings,
        gemini_client=mock_gemini_client,
        storage_service=mock_storage,
        session_manager=mock_session_manager,
    )


class TestGenerateTryon:
    """Tests for the generate_tryon method."""

    @pytest.mark.asyncio
    async def test_successful_tryon_with_new_photo(self, service, mock_gemini_client, mock_storage, mock_session_manager):
        """Test successful try-on with a freshly uploaded photo."""
        photo_bytes = _create_test_image(600, 600)

        with patch("app.services.virtual_tryon.VirtualTryOnService._download_from_s3", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = _create_test_image(512, 512, "PNG")

            result = await service.generate_tryon(
                jewelry_image_id="users/test-user/designs/necklace-design.png",
                user_photo=photo_bytes,
                reuse_photo=False,
                user_id="test-user",
                session_id="test-session",
                content_type="image/jpeg",
            )

        assert "composite_image_url" in result
        assert "original_photo_url" in result
        assert "jewelry_type_detected" in result
        assert "placement_body_part" in result
        # Photo was uploaded to S3
        assert mock_storage.upload_image.call_count >= 1
        # Composite was saved to session
        assert mock_session_manager.add_item.call_count >= 1

    @pytest.mark.asyncio
    async def test_successful_tryon_with_reuse_photo(self, service, mock_gemini_client, mock_storage, mock_session_manager):
        """Test try-on with reuse_photo=True retrieves from session."""
        # Set up session with a previous photo
        mock_session_manager.get_session = AsyncMock(
            return_value=Session(
                user_id="test-user",
                items=[
                    SessionItem(
                        item_id="prev-photo-id",
                        item_type="tryon_photo",
                        image_url="users/test-user/tryon/prev-photo.jpg",
                        metadata={"content_type": "image/jpeg", "is_user_photo": True},
                        created_at=datetime.now(timezone.utc),
                        is_selected=False,
                        parent_id=None,
                    )
                ],
                created_at=datetime.now(timezone.utc),
                ttl=int(datetime.now(timezone.utc).timestamp()) + 86400,
                branches={},
            )
        )

        with patch("app.services.virtual_tryon.VirtualTryOnService._download_from_s3", new_callable=AsyncMock) as mock_dl:
            # Return valid image for both jewelry and photo downloads
            mock_dl.return_value = _create_test_image(600, 600)

            result = await service.generate_tryon(
                jewelry_image_id="users/test-user/designs/necklace-design.png",
                user_photo=None,
                reuse_photo=True,
                user_id="test-user",
                session_id="test-session",
                content_type="image/jpeg",
            )

        assert result["composite_image_url"] is not None
        assert result["original_photo_url"] is not None

    @pytest.mark.asyncio
    async def test_reuse_photo_no_previous_photo_raises_400(self, service, mock_session_manager):
        """Test that reuse_photo=True with no previous photo raises 400."""
        mock_session_manager.get_session = AsyncMock(
            return_value=Session(
                user_id="test-user",
                items=[],
                created_at=datetime.now(timezone.utc),
                ttl=int(datetime.now(timezone.utc).timestamp()) + 86400,
                branches={},
            )
        )

        with pytest.raises(HTTPException) as exc_info:
            await service.generate_tryon(
                jewelry_image_id="users/test-user/designs/ring.png",
                user_photo=None,
                reuse_photo=True,
                user_id="test-user",
                session_id="test-session",
            )

        assert exc_info.value.status_code == 400
        assert "NO_PREVIOUS_PHOTO" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_missing_photo_and_no_reuse_raises_400(self, service):
        """Test that no photo and reuse_photo=False raises 400."""
        with pytest.raises(HTTPException) as exc_info:
            await service.generate_tryon(
                jewelry_image_id="users/test-user/designs/ring.png",
                user_photo=None,
                reuse_photo=False,
                user_id="test-user",
                session_id="test-session",
            )

        assert exc_info.value.status_code == 400
        assert "MISSING_PHOTO" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_low_resolution_photo_raises_400(self, service):
        """Test that a photo below 500x500 raises 400."""
        small_photo = _create_test_image(300, 300)

        with pytest.raises(HTTPException) as exc_info:
            await service.generate_tryon(
                jewelry_image_id="users/test-user/designs/ring.png",
                user_photo=small_photo,
                reuse_photo=False,
                user_id="test-user",
                session_id="test-session",
                content_type="image/jpeg",
            )

        assert exc_info.value.status_code == 400
        assert "RESOLUTION_TOO_LOW" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_unsupported_format_raises_415(self, service):
        """Test that unsupported format raises 415."""
        photo_bytes = _create_test_image(600, 600)

        with pytest.raises(HTTPException) as exc_info:
            await service.generate_tryon(
                jewelry_image_id="users/test-user/designs/ring.png",
                user_photo=photo_bytes,
                reuse_photo=False,
                user_id="test-user",
                session_id="test-session",
                content_type="image/bmp",
            )

        assert exc_info.value.status_code == 415


class TestGeminiErrors:
    """Tests for Gemini error handling."""

    @pytest.mark.asyncio
    async def test_gemini_timeout_raises_408(self, service, mock_gemini_client):
        """Test that Gemini timeout is mapped to 408."""
        mock_gemini_client.generate_tryon.side_effect = GeminiTimeoutError("Timeout")
        photo_bytes = _create_test_image(600, 600)

        with patch("app.services.virtual_tryon.VirtualTryOnService._download_from_s3", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = _create_test_image(512, 512, "PNG")

            with pytest.raises(HTTPException) as exc_info:
                await service.generate_tryon(
                    jewelry_image_id="users/test-user/designs/necklace.png",
                    user_photo=photo_bytes,
                    reuse_photo=False,
                    user_id="test-user",
                    session_id="test-session",
                    content_type="image/jpeg",
                )

        assert exc_info.value.status_code == 408
        assert "TRYON_TIMEOUT" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_multiple_people_detected_raises_400(self, service, mock_gemini_client):
        """Test that multiple people detection raises 400."""
        mock_gemini_client.generate_tryon.side_effect = GeminiServiceError(
            "MULTIPLE_PEOPLE_DETECTED"
        )
        photo_bytes = _create_test_image(600, 600)

        with patch("app.services.virtual_tryon.VirtualTryOnService._download_from_s3", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = _create_test_image(512, 512, "PNG")

            with pytest.raises(HTTPException) as exc_info:
                await service.generate_tryon(
                    jewelry_image_id="users/test-user/designs/necklace.png",
                    user_photo=photo_bytes,
                    reuse_photo=False,
                    user_id="test-user",
                    session_id="test-session",
                    content_type="image/jpeg",
                )

        assert exc_info.value.status_code == 400
        assert "MULTIPLE_PEOPLE" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_body_part_not_detected_raises_400(self, service, mock_gemini_client):
        """Test that body part not detected raises 400."""
        mock_gemini_client.generate_tryon.side_effect = GeminiServiceError(
            "BODY_PART_NOT_DETECTED:neck"
        )
        photo_bytes = _create_test_image(600, 600)

        with patch("app.services.virtual_tryon.VirtualTryOnService._download_from_s3", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = _create_test_image(512, 512, "PNG")

            with pytest.raises(HTTPException) as exc_info:
                await service.generate_tryon(
                    jewelry_image_id="users/test-user/designs/necklace.png",
                    user_photo=photo_bytes,
                    reuse_photo=False,
                    user_id="test-user",
                    session_id="test-session",
                    content_type="image/jpeg",
                )

        assert exc_info.value.status_code == 400
        assert "BODY_PART_NOT_DETECTED" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_generic_gemini_error_raises_500(self, service, mock_gemini_client):
        """Test that a generic Gemini error raises 500."""
        mock_gemini_client.generate_tryon.side_effect = GeminiServiceError(
            "Something unexpected happened"
        )
        photo_bytes = _create_test_image(600, 600)

        with patch("app.services.virtual_tryon.VirtualTryOnService._download_from_s3", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = _create_test_image(512, 512, "PNG")

            with pytest.raises(HTTPException) as exc_info:
                await service.generate_tryon(
                    jewelry_image_id="users/test-user/designs/necklace.png",
                    user_photo=photo_bytes,
                    reuse_photo=False,
                    user_id="test-user",
                    session_id="test-session",
                    content_type="image/jpeg",
                )

        assert exc_info.value.status_code == 500
        assert "TRYON_SERVICE_ERROR" in str(exc_info.value.detail)


class TestJewelryTypeDetection:
    """Tests for jewelry type detection from image ID."""

    def test_detects_necklace(self, service):
        """Test necklace detection from key."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/necklace-gold.png"
        )
        assert jewelry_type == "necklace"
        assert placement["body_part"] == "neck"

    def test_detects_ring(self, service):
        """Test ring detection from key."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/diamond-ring.png"
        )
        assert jewelry_type == "ring"
        assert placement["body_part"] == "finger"

    def test_detects_earring(self, service):
        """Test earring detection from key."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/earring-set.png"
        )
        assert jewelry_type == "earring"
        assert placement["body_part"] == "ear"

    def test_detects_bangle(self, service):
        """Test bangle detection from key."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/gold-bangle.png"
        )
        assert jewelry_type == "bangle"
        assert placement["body_part"] == "wrist"

    def test_detects_nose_ring(self, service):
        """Test nose ring detection from key."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/nose_ring-gold.png"
        )
        assert jewelry_type == "nose_ring"
        assert placement["body_part"] == "nose"

    def test_detects_pendant(self, service):
        """Test pendant detection from key."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/pendant-ruby.png"
        )
        assert jewelry_type == "pendant"
        assert placement["body_part"] == "neck"

    def test_defaults_to_necklace_for_unknown(self, service):
        """Test that unknown types default to necklace."""
        jewelry_type, placement = service._detect_jewelry_type(
            "users/user1/designs/abc123.png"
        )
        assert jewelry_type == "necklace"
        assert placement["body_part"] == "neck"


class TestBuildInstruction:
    """Tests for instruction prompt building."""

    def test_instruction_contains_jewelry_type(self, service):
        """Test that instruction mentions the jewelry type."""
        placement = JEWELRY_PLACEMENT_MAP["ring"]
        instruction = service._build_instruction("ring", placement)
        assert "ring" in instruction
        assert "finger" in instruction

    def test_instruction_contains_multi_person_check(self, service):
        """Test that instruction includes multi-person detection directive."""
        placement = JEWELRY_PLACEMENT_MAP["necklace"]
        instruction = service._build_instruction("necklace", placement)
        assert "MULTIPLE_PEOPLE_DETECTED" in instruction

    def test_instruction_contains_body_part_check(self, service):
        """Test that instruction includes body part detection check."""
        placement = JEWELRY_PLACEMENT_MAP["bangle"]
        instruction = service._build_instruction("bangle", placement)
        assert "BODY_PART_NOT_DETECTED" in instruction
        assert "wrist" in instruction
