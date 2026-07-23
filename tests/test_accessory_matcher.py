"""Unit tests for the AccessoryMatcherService."""

import base64
from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.enums import AccessoryType
from app.services.accessory_matcher import (
    AccessoryMatcherService,
    StyleIdentificationError,
)
from app.services.bedrock_client import (
    BedrockContentFilterError,
    BedrockServiceError,
    BedrockTimeoutError,
)


@pytest.fixture
def mock_settings():
    """Create mock settings."""
    settings = MagicMock()
    settings.aws_region = "us-east-1"
    settings.aws_access_key_id = "test-key"
    settings.aws_secret_access_key = "test-secret"
    settings.s3_bucket_name = "test-bucket"
    settings.s3_presigned_url_expiry = 3600
    settings.dynamodb_sessions_table = "test-sessions"
    settings.session_max_items = 50
    settings.session_max_branches_per_parent = 10
    settings.session_ttl_seconds = 86400
    settings.bedrock_region = "us-east-1"
    settings.bedrock_model_id = "amazon.titan-image-generator-v2:0"
    settings.bedrock_max_retries = 3
    settings.bedrock_backoff_base = 2
    settings.bedrock_timeout = 30
    return settings


@pytest.fixture
def fake_image_b64():
    """Create a fake base64-encoded image."""
    # Simple 1x1 pixel PNG
    pixel_data = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00"
        b"\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00"
        b"\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return base64.b64encode(pixel_data).decode("utf-8")


@pytest.fixture
def mock_storage():
    """Create mock storage service."""
    storage = MagicMock()
    storage._s3_client = MagicMock()
    storage._bucket_name = "test-bucket"

    # Mock upload_with_thumbnail
    async def mock_upload_with_thumbnail(user_id, category, image_bytes, content_type):
        return ("users/test/accessories/img.png", "users/test/accessories/thumb.png")

    storage.upload_with_thumbnail = mock_upload_with_thumbnail

    # Mock get_presigned_url
    async def mock_get_presigned_url(key):
        return f"https://s3.amazonaws.com/test-bucket/{key}?signed=true"

    storage.get_presigned_url = mock_get_presigned_url

    # Mock upload_image
    async def mock_upload_image(user_id, category, image_bytes, content_type):
        return f"users/{user_id}/{category}/uploaded.png"

    storage.upload_image = mock_upload_image

    return storage


@pytest.fixture
def mock_session_manager():
    """Create mock session manager."""
    session_manager = MagicMock()

    async def mock_add_item(user_id, session_id, item):
        return item

    session_manager.add_item = mock_add_item
    return session_manager


@pytest.fixture
def mock_bedrock_client(fake_image_b64):
    """Create mock Bedrock client returning 2 images."""
    client = MagicMock()
    client.invoke_titan_image.return_value = [fake_image_b64, fake_image_b64]
    return client


@pytest.fixture
def service(mock_settings, mock_storage, mock_session_manager, mock_bedrock_client):
    """Create AccessoryMatcherService with mocked dependencies."""
    return AccessoryMatcherService(
        settings=mock_settings,
        storage=mock_storage,
        session_manager=mock_session_manager,
        bedrock_client=mock_bedrock_client,
    )


class TestAccessoryMatcherService:
    """Tests for the AccessoryMatcherService."""

    @pytest.mark.asyncio
    async def test_match_accessories_with_session_image(
        self, service, mock_storage, fake_image_b64
    ):
        """Test matching accessories from a session image."""
        # Mock S3 get_object for session image
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        result = await service.match_accessories(
            source_image_id="users/test/designs/img.png",
            source_upload=None,
            sample_id=None,
            accessory_types=[AccessoryType.RING],
            user_id="user-123",
            session_id="session-456",
        )

        assert AccessoryType.RING in result
        assert len(result[AccessoryType.RING]) >= 2

    @pytest.mark.asyncio
    async def test_match_accessories_with_upload(
        self, service, fake_image_b64
    ):
        """Test matching accessories from a direct upload."""
        mock_upload = MagicMock()
        mock_upload.content_type = "image/png"

        async def mock_read():
            return base64.b64decode(fake_image_b64)

        mock_upload.read = mock_read

        result = await service.match_accessories(
            source_image_id=None,
            source_upload=mock_upload,
            sample_id=None,
            accessory_types=[AccessoryType.NECKLACE],
            user_id="user-123",
            session_id="session-456",
        )

        assert AccessoryType.NECKLACE in result
        assert len(result[AccessoryType.NECKLACE]) >= 2

    @pytest.mark.asyncio
    async def test_match_accessories_with_sample(
        self, service, mock_storage, fake_image_b64
    ):
        """Test matching accessories from a sample gallery image."""
        # Mock S3 get_object for sample - first extension match
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        result = await service.match_accessories(
            source_image_id=None,
            source_upload=None,
            sample_id="necklace_01",
            accessory_types=[AccessoryType.BANGLE],
            user_id="user-123",
            session_id="session-456",
        )

        assert AccessoryType.BANGLE in result
        assert len(result[AccessoryType.BANGLE]) >= 2

    @pytest.mark.asyncio
    async def test_match_multiple_accessory_types(
        self, service, mock_storage, fake_image_b64
    ):
        """Test matching multiple accessory types at once."""
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        types = [AccessoryType.RING, AccessoryType.EARRING, AccessoryType.PENDANT]

        result = await service.match_accessories(
            source_image_id="users/test/designs/img.png",
            source_upload=None,
            sample_id=None,
            accessory_types=types,
            user_id="user-123",
            session_id="session-456",
        )

        for t in types:
            assert t in result
            assert len(result[t]) >= 2

    @pytest.mark.asyncio
    async def test_no_source_raises_value_error(self, service):
        """Test that no source provided raises ValueError."""
        with pytest.raises(ValueError, match="No source image provided"):
            await service.match_accessories(
                source_image_id=None,
                source_upload=None,
                sample_id=None,
                accessory_types=[AccessoryType.RING],
                user_id="user-123",
                session_id="session-456",
            )

    @pytest.mark.asyncio
    async def test_retry_on_style_identification_failure(
        self, service, mock_storage, mock_bedrock_client, fake_image_b64
    ):
        """Test retry logic - succeeds on 2nd attempt after initial failure."""
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        # Fail on first call, succeed on second
        mock_bedrock_client.invoke_titan_image.side_effect = [
            BedrockContentFilterError("Style not identified"),
            [fake_image_b64, fake_image_b64],
        ]

        result = await service.match_accessories(
            source_image_id="users/test/designs/img.png",
            source_upload=None,
            sample_id=None,
            accessory_types=[AccessoryType.RING],
            user_id="user-123",
            session_id="session-456",
        )

        assert AccessoryType.RING in result
        assert len(result[AccessoryType.RING]) >= 2
        assert mock_bedrock_client.invoke_titan_image.call_count == 2

    @pytest.mark.asyncio
    async def test_terminal_error_after_max_retries(
        self, service, mock_storage, mock_bedrock_client, fake_image_b64
    ):
        """Test terminal error after 4 failed attempts (3 retries)."""
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        # Fail all 4 attempts
        mock_bedrock_client.invoke_titan_image.side_effect = [
            BedrockServiceError("Service error"),
            BedrockTimeoutError("Timeout"),
            BedrockContentFilterError("Content filtered"),
            BedrockServiceError("Service error again"),
        ]

        with pytest.raises(StyleIdentificationError, match="Could not identify"):
            await service.match_accessories(
                source_image_id="users/test/designs/img.png",
                source_upload=None,
                sample_id=None,
                accessory_types=[AccessoryType.RING],
                user_id="user-123",
                session_id="session-456",
            )

        assert mock_bedrock_client.invoke_titan_image.call_count == 4

    @pytest.mark.asyncio
    async def test_all_accessory_types_have_prompts(self, service):
        """Test that all AccessoryType enum values have a prompt template."""
        for accessory_type in AccessoryType:
            assert accessory_type in service.ACCESSORY_PROMPTS
            assert len(service.ACCESSORY_PROMPTS[accessory_type]) > 0

    @pytest.mark.asyncio
    async def test_design_images_have_required_fields(
        self, service, mock_storage, fake_image_b64
    ):
        """Test that returned DesignImage objects have all required fields."""
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        result = await service.match_accessories(
            source_image_id="users/test/designs/img.png",
            source_upload=None,
            sample_id=None,
            accessory_types=[AccessoryType.EARRING],
            user_id="user-123",
            session_id="session-456",
        )

        for design_image in result[AccessoryType.EARRING]:
            assert design_image.image_id is not None
            assert design_image.url is not None
            assert design_image.thumbnail_url is not None
            assert design_image.created_at is not None
            assert isinstance(design_image.created_at, datetime)

    @pytest.mark.asyncio
    async def test_source_priority_session_over_upload(
        self, service, mock_storage, fake_image_b64
    ):
        """Test that session image takes priority when both are provided."""
        mock_body = MagicMock()
        mock_body.read.return_value = base64.b64decode(fake_image_b64)
        mock_storage._s3_client.get_object.return_value = {"Body": mock_body}

        mock_upload = MagicMock()

        result = await service.match_accessories(
            source_image_id="users/test/designs/img.png",
            source_upload=mock_upload,
            sample_id="necklace_01",
            accessory_types=[AccessoryType.RING],
            user_id="user-123",
            session_id="session-456",
        )

        # Should use session image (get_object called for session key)
        mock_storage._s3_client.get_object.assert_called_with(
            Bucket="test-bucket",
            Key="users/test/designs/img.png",
        )
        assert AccessoryType.RING in result

    @pytest.mark.asyncio
    async def test_sample_not_found_raises_value_error(
        self, service, mock_storage
    ):
        """Test that a non-existent sample raises ValueError."""
        # All extensions fail
        mock_storage._s3_client.get_object.side_effect = Exception("NoSuchKey")

        with pytest.raises(ValueError, match="not found in the gallery"):
            await service.match_accessories(
                source_image_id=None,
                source_upload=None,
                sample_id="nonexistent_99",
                accessory_types=[AccessoryType.RING],
                user_id="user-123",
                session_id="session-456",
            )
