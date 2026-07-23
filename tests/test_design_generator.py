"""Unit tests for the DesignGeneratorService."""

import base64
from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from app.models.design import DesignImage
from app.models.session import SessionItem
from app.services.design_generator import DesignGeneratorService


@pytest.fixture
def mock_bedrock_client():
    """Mock BedrockImageClient that returns 4 valid base64 images."""
    client = MagicMock()
    # Generate 4 small valid base64-encoded PNG images
    images = []
    for _ in range(4):
        img = Image.new("RGB", (512, 512), color=(128, 128, 128))
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        images.append(base64.b64encode(buffer.getvalue()).decode("utf-8"))
    client.invoke_titan_image.return_value = images
    return client


@pytest.fixture
def mock_storage_service():
    """Mock S3StorageService."""
    service = MagicMock()
    service.upload_with_thumbnail = AsyncMock(
        side_effect=lambda user_id, category, image_bytes, content_type: (
            f"users/{user_id}/{category}/img-key.png",
            f"users/{user_id}/{category}/thumb-key.png",
        )
    )
    service.get_presigned_url = AsyncMock(
        side_effect=lambda key: f"https://s3.example.com/{key}?signed=true"
    )
    return service


@pytest.fixture
def mock_session_manager():
    """Mock SessionManager."""
    manager = MagicMock()
    manager.add_item = AsyncMock(side_effect=lambda user_id, session_id, item: item)
    return manager


@pytest.fixture
def design_generator(mock_bedrock_client, mock_storage_service, mock_session_manager):
    """Create DesignGeneratorService with mocked dependencies."""
    return DesignGeneratorService(
        bedrock_client=mock_bedrock_client,
        storage_service=mock_storage_service,
        session_manager=mock_session_manager,
    )


@pytest.fixture
def sample_image_bytes():
    """Generate sample image bytes for testing."""
    img = Image.new("RGB", (512, 512), color=(255, 0, 0))
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


class TestGenerateDesignsTextOnly:
    """Tests for text-only design generation."""

    @pytest.mark.asyncio
    async def test_returns_exactly_4_design_images(self, design_generator):
        """Text-only generation returns exactly 4 DesignImage objects."""
        results = await design_generator.generate_designs(
            user_id="user-123",
            session_id="session-abc",
            text_prompt="A gold ring with emerald stone in vintage style",
        )

        assert len(results) == 4
        for design in results:
            assert isinstance(design, DesignImage)

    @pytest.mark.asyncio
    async def test_uses_text_image_task_type(
        self, design_generator, mock_bedrock_client
    ):
        """Text-only calls Bedrock with TEXT_IMAGE task type."""
        await design_generator.generate_designs(
            user_id="user-123",
            session_id="session-abc",
            text_prompt="A silver necklace with diamond pendant",
        )

        mock_bedrock_client.invoke_titan_image.assert_called_once()
        call_args = mock_bedrock_client.invoke_titan_image.call_args
        assert call_args[1]["task_type"] == "TEXT_IMAGE"
        assert call_args[1]["params"] == {
            "text": "A silver necklace with diamond pendant"
        }

    @pytest.mark.asyncio
    async def test_uses_correct_config(self, design_generator, mock_bedrock_client):
        """Bedrock request uses numberOfImages=4, height=512, width=512, cfgScale=8.0."""
        await design_generator.generate_designs(
            user_id="user-123",
            session_id="session-abc",
            text_prompt="A platinum bracelet with sapphires",
        )

        call_args = mock_bedrock_client.invoke_titan_image.call_args
        config = call_args[1]["config"]
        assert config["numberOfImages"] == 4
        assert config["height"] == 512
        assert config["width"] == 512
        assert config["cfgScale"] == 8.0

    @pytest.mark.asyncio
    async def test_design_images_have_presigned_urls(self, design_generator):
        """Each DesignImage has a valid presigned URL and thumbnail URL."""
        results = await design_generator.generate_designs(
            user_id="user-123",
            session_id="session-abc",
            text_prompt="A rose gold earring with rubies",
        )

        for design in results:
            assert "https://s3.example.com/" in design.url
            assert "signed=true" in design.url
            assert "https://s3.example.com/" in design.thumbnail_url
            assert "signed=true" in design.thumbnail_url

    @pytest.mark.asyncio
    async def test_design_images_have_unique_ids(self, design_generator):
        """Each DesignImage has a unique image_id."""
        results = await design_generator.generate_designs(
            user_id="user-123",
            session_id="session-abc",
            text_prompt="A white gold pendant with diamonds",
        )

        ids = [d.image_id for d in results]
        assert len(set(ids)) == 4

    @pytest.mark.asyncio
    async def test_design_images_have_timestamps(self, design_generator):
        """Each DesignImage has a created_at timestamp."""
        results = await design_generator.generate_designs(
            user_id="user-123",
            session_id="session-abc",
            text_prompt="A silver bangle with engraving",
        )

        for design in results:
            assert isinstance(design.created_at, datetime)


class TestGenerateDesignsWithImage:
    """Tests for image+text design generation."""

    @pytest.mark.asyncio
    async def test_returns_exactly_4_design_images(
        self, design_generator, sample_image_bytes
    ):
        """Image+text generation returns exactly 4 DesignImage objects."""
        results = await design_generator.generate_designs(
            user_id="user-456",
            session_id="session-def",
            text_prompt="Convert this to a modern gold design",
            image=sample_image_bytes,
        )

        assert len(results) == 4

    @pytest.mark.asyncio
    async def test_uses_image_variation_task_type(
        self, design_generator, mock_bedrock_client, sample_image_bytes
    ):
        """Image+text calls Bedrock with IMAGE_VARIATION task type."""
        await design_generator.generate_designs(
            user_id="user-456",
            session_id="session-def",
            text_prompt="Make this into a platinum piece",
            image=sample_image_bytes,
        )

        mock_bedrock_client.invoke_titan_image.assert_called_once()
        call_args = mock_bedrock_client.invoke_titan_image.call_args
        assert call_args[1]["task_type"] == "IMAGE_VARIATION"

    @pytest.mark.asyncio
    async def test_image_passed_as_base64(
        self, design_generator, mock_bedrock_client, sample_image_bytes
    ):
        """Image is encoded as base64 in the params."""
        await design_generator.generate_designs(
            user_id="user-456",
            session_id="session-def",
            text_prompt="Render in rose gold style",
            image=sample_image_bytes,
        )

        call_args = mock_bedrock_client.invoke_titan_image.call_args
        params = call_args[1]["params"]
        assert "images" in params
        assert len(params["images"]) == 1
        # Verify it's valid base64
        decoded = base64.b64decode(params["images"][0])
        assert decoded == sample_image_bytes

    @pytest.mark.asyncio
    async def test_text_included_in_variation_params(
        self, design_generator, mock_bedrock_client, sample_image_bytes
    ):
        """Text prompt is included in IMAGE_VARIATION params (text takes priority)."""
        prompt = "A modern minimalist ring in white gold"
        await design_generator.generate_designs(
            user_id="user-456",
            session_id="session-def",
            text_prompt=prompt,
            image=sample_image_bytes,
        )

        call_args = mock_bedrock_client.invoke_titan_image.call_args
        params = call_args[1]["params"]
        assert params["text"] == prompt


class TestSessionIntegration:
    """Tests for session saving behavior."""

    @pytest.mark.asyncio
    async def test_saves_4_items_to_session(
        self, design_generator, mock_session_manager
    ):
        """All 4 generated designs are saved as session items."""
        await design_generator.generate_designs(
            user_id="user-789",
            session_id="session-ghi",
            text_prompt="Elegant diamond necklace in traditional style",
        )

        assert mock_session_manager.add_item.call_count == 4

    @pytest.mark.asyncio
    async def test_session_items_have_correct_type(
        self, design_generator, mock_session_manager
    ):
        """Session items are saved with item_type='design'."""
        await design_generator.generate_designs(
            user_id="user-789",
            session_id="session-ghi",
            text_prompt="A chunky gold bracelet with geometric patterns",
        )

        for call in mock_session_manager.add_item.call_args_list:
            item = call[0][2]  # Third positional arg is the SessionItem
            assert item.item_type == "design"

    @pytest.mark.asyncio
    async def test_session_items_contain_prompt_metadata(
        self, design_generator, mock_session_manager
    ):
        """Session items store the text prompt in metadata."""
        prompt = "A vintage silver brooch with amethyst stones"
        await design_generator.generate_designs(
            user_id="user-789",
            session_id="session-ghi",
            text_prompt=prompt,
        )

        for call in mock_session_manager.add_item.call_args_list:
            item = call[0][2]
            assert item.metadata["text_prompt"] == prompt
            assert item.metadata["task_type"] == "TEXT_IMAGE"
            assert item.metadata["has_source_image"] is False

    @pytest.mark.asyncio
    async def test_session_items_metadata_with_image(
        self, design_generator, mock_session_manager, sample_image_bytes
    ):
        """Session items store source image flag when image is provided."""
        await design_generator.generate_designs(
            user_id="user-789",
            session_id="session-ghi",
            text_prompt="Transform to modern gold design",
            image=sample_image_bytes,
        )

        for call in mock_session_manager.add_item.call_args_list:
            item = call[0][2]
            assert item.metadata["task_type"] == "IMAGE_VARIATION"
            assert item.metadata["has_source_image"] is True


class TestStorageIntegration:
    """Tests for S3 upload behavior."""

    @pytest.mark.asyncio
    async def test_uploads_4_images_with_thumbnails(
        self, design_generator, mock_storage_service
    ):
        """All 4 images are uploaded with thumbnails to S3."""
        await design_generator.generate_designs(
            user_id="user-100",
            session_id="session-xyz",
            text_prompt="A delicate pearl necklace with gold chain",
        )

        assert mock_storage_service.upload_with_thumbnail.call_count == 4

    @pytest.mark.asyncio
    async def test_uploads_to_designs_category(
        self, design_generator, mock_storage_service
    ):
        """Images are uploaded to the 'designs' category."""
        await design_generator.generate_designs(
            user_id="user-100",
            session_id="session-xyz",
            text_prompt="A statement cocktail ring with colored gems",
        )

        for call in mock_storage_service.upload_with_thumbnail.call_args_list:
            kwargs = call[1] if call[1] else {}
            args = call[0] if call[0] else ()
            # Check category argument (second positional arg)
            if args:
                assert args[1] == "designs"

    @pytest.mark.asyncio
    async def test_generates_presigned_urls_for_each_image(
        self, design_generator, mock_storage_service
    ):
        """Presigned URLs are generated for both image and thumbnail."""
        await design_generator.generate_designs(
            user_id="user-100",
            session_id="session-xyz",
            text_prompt="A classic solitaire engagement ring",
        )

        # 4 images * 2 URLs (image + thumbnail) = 8 calls
        assert mock_storage_service.get_presigned_url.call_count == 8
