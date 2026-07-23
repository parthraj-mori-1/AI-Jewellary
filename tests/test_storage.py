"""Unit tests for the S3 storage service."""

import pytest
from io import BytesIO
from unittest.mock import MagicMock, patch

from PIL import Image

from app.config.settings import Settings
from app.services.storage import S3StorageService, VALID_CATEGORIES, _content_type_to_extension


@pytest.fixture
def settings():
    """Create test settings."""
    return Settings(
        aws_region="us-east-1",
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
        s3_bucket_name="test-bucket",
        s3_presigned_url_expiry=3600,
    )


@pytest.fixture
def mock_s3_client():
    """Create a mock boto3 S3 client."""
    return MagicMock()


@pytest.fixture
def storage_service(settings, mock_s3_client):
    """Create an S3StorageService with a mocked S3 client."""
    with patch("app.services.storage.boto3.client", return_value=mock_s3_client):
        service = S3StorageService(settings)
    return service


@pytest.fixture
def sample_png_bytes():
    """Generate a small PNG image as bytes."""
    img = Image.new("RGB", (512, 512), color=(255, 0, 0))
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def sample_jpeg_bytes():
    """Generate a small JPEG image as bytes."""
    img = Image.new("RGB", (800, 600), color=(0, 128, 255))
    buffer = BytesIO()
    img.save(buffer, format="JPEG")
    return buffer.getvalue()


class TestUploadImage:
    """Tests for upload_image method."""

    @pytest.mark.asyncio
    async def test_upload_image_returns_key_with_correct_structure(
        self, storage_service, sample_png_bytes
    ):
        """Upload returns a key formatted as users/{user_id}/{category}/{uuid}.png."""
        key = await storage_service.upload_image(
            "user-123", "designs", sample_png_bytes, "image/png"
        )

        assert key.startswith("users/user-123/designs/")
        assert key.endswith(".png")

    @pytest.mark.asyncio
    async def test_upload_image_sets_content_type(
        self, storage_service, mock_s3_client, sample_jpeg_bytes
    ):
        """Upload passes the correct content type to S3."""
        await storage_service.upload_image(
            "user-456", "uploads", sample_jpeg_bytes, "image/jpeg"
        )

        mock_s3_client.put_object.assert_called_once()
        call_kwargs = mock_s3_client.put_object.call_args[1]
        assert call_kwargs["ContentType"] == "image/jpeg"
        assert call_kwargs["Bucket"] == "test-bucket"

    @pytest.mark.asyncio
    async def test_upload_image_webp_extension(self, storage_service, sample_png_bytes):
        """Upload with webp content type produces .webp extension."""
        key = await storage_service.upload_image(
            "user-789", "materials", sample_png_bytes, "image/webp"
        )
        assert key.endswith(".webp")

    @pytest.mark.asyncio
    async def test_upload_image_invalid_category_raises(
        self, storage_service, sample_png_bytes
    ):
        """Upload with unsupported category raises ValueError."""
        with pytest.raises(ValueError, match="Invalid category"):
            await storage_service.upload_image(
                "user-123", "invalid_category", sample_png_bytes
            )

    @pytest.mark.asyncio
    async def test_upload_image_all_valid_categories(
        self, storage_service, sample_png_bytes
    ):
        """All valid categories are accepted."""
        for category in VALID_CATEGORIES:
            key = await storage_service.upload_image(
                "user-1", category, sample_png_bytes
            )
            assert f"/{category}/" in key


class TestGetPresignedUrl:
    """Tests for get_presigned_url method."""

    @pytest.mark.asyncio
    async def test_get_presigned_url_calls_s3(self, storage_service, mock_s3_client):
        """Presigned URL generation calls generate_presigned_url with correct params."""
        mock_s3_client.generate_presigned_url.return_value = (
            "https://test-bucket.s3.amazonaws.com/users/u1/designs/abc.png?signature=xyz"
        )

        url = await storage_service.get_presigned_url("users/u1/designs/abc.png")

        mock_s3_client.generate_presigned_url.assert_called_once_with(
            "get_object",
            Params={"Bucket": "test-bucket", "Key": "users/u1/designs/abc.png"},
            ExpiresIn=3600,
        )
        assert "test-bucket" in url

    @pytest.mark.asyncio
    async def test_get_presigned_url_returns_string(
        self, storage_service, mock_s3_client
    ):
        """Presigned URL returns a string."""
        mock_s3_client.generate_presigned_url.return_value = "https://example.com/img"
        url = await storage_service.get_presigned_url("some/key.png")
        assert isinstance(url, str)


class TestGenerateThumbnail:
    """Tests for generate_thumbnail method."""

    @pytest.mark.asyncio
    async def test_thumbnail_default_size(self, storage_service, sample_png_bytes):
        """Thumbnail defaults to 256x256 max dimensions."""
        result = await storage_service.generate_thumbnail(sample_png_bytes)
        img = Image.open(BytesIO(result))
        assert img.width <= 256
        assert img.height <= 256

    @pytest.mark.asyncio
    async def test_thumbnail_custom_size(self, storage_service, sample_png_bytes):
        """Thumbnail respects custom size parameter."""
        result = await storage_service.generate_thumbnail(sample_png_bytes, size=(128, 128))
        img = Image.open(BytesIO(result))
        assert img.width <= 128
        assert img.height <= 128

    @pytest.mark.asyncio
    async def test_thumbnail_returns_png(self, storage_service, sample_jpeg_bytes):
        """Thumbnail always returns PNG format bytes."""
        result = await storage_service.generate_thumbnail(sample_jpeg_bytes)
        img = Image.open(BytesIO(result))
        assert img.format == "PNG"

    @pytest.mark.asyncio
    async def test_thumbnail_preserves_aspect_ratio(self, storage_service):
        """Thumbnail maintains aspect ratio for non-square images."""
        # Create a 800x400 (2:1) image
        img = Image.new("RGB", (800, 400), color=(0, 255, 0))
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        wide_image_bytes = buffer.getvalue()

        result = await storage_service.generate_thumbnail(wide_image_bytes)
        thumb = Image.open(BytesIO(result))

        # With a 256x256 target, 800x400 should become 256x128 (preserving 2:1)
        assert thumb.width == 256
        assert thumb.height == 128


class TestUploadWithThumbnail:
    """Tests for upload_with_thumbnail method."""

    @pytest.mark.asyncio
    async def test_upload_with_thumbnail_returns_two_keys(
        self, storage_service, sample_png_bytes
    ):
        """upload_with_thumbnail returns a tuple of (image_key, thumbnail_key)."""
        image_key, thumbnail_key = await storage_service.upload_with_thumbnail(
            "user-1", "designs", sample_png_bytes
        )

        assert image_key.startswith("users/user-1/designs/")
        assert thumbnail_key.startswith("users/user-1/designs/")
        assert image_key != thumbnail_key

    @pytest.mark.asyncio
    async def test_upload_with_thumbnail_both_are_png_keys(
        self, storage_service, sample_jpeg_bytes
    ):
        """Thumbnail key always ends in .png regardless of source format."""
        image_key, thumbnail_key = await storage_service.upload_with_thumbnail(
            "user-2", "uploads", sample_jpeg_bytes, "image/jpeg"
        )

        assert image_key.endswith(".jpg")
        assert thumbnail_key.endswith(".png")


class TestGetSampleImages:
    """Tests for get_sample_images method."""

    @pytest.mark.asyncio
    async def test_get_sample_images_returns_list(
        self, storage_service, mock_s3_client
    ):
        """get_sample_images returns a list of dicts with key and url."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [
                {"Key": "samples/necklace_01.jpg"},
                {"Key": "samples/ring_01.jpg"},
            ]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://example.com/img"

        samples = await storage_service.get_sample_images()

        assert len(samples) == 2
        assert samples[0]["key"] == "samples/necklace_01.jpg"
        assert "url" in samples[0]

    @pytest.mark.asyncio
    async def test_get_sample_images_skips_directory_marker(
        self, storage_service, mock_s3_client
    ):
        """get_sample_images skips the 'samples/' directory marker entry."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [
                {"Key": "samples/"},
                {"Key": "samples/bangle_01.png"},
            ]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://example.com/img"

        samples = await storage_service.get_sample_images()

        assert len(samples) == 1
        assert samples[0]["key"] == "samples/bangle_01.png"

    @pytest.mark.asyncio
    async def test_get_sample_images_empty_bucket(
        self, storage_service, mock_s3_client
    ):
        """get_sample_images returns empty list when no samples exist."""
        mock_s3_client.list_objects_v2.return_value = {}

        samples = await storage_service.get_sample_images()

        assert samples == []


class TestContentTypeToExtension:
    """Tests for the _content_type_to_extension helper."""

    def test_png_extension(self):
        assert _content_type_to_extension("image/png") == "png"

    def test_jpeg_extension(self):
        assert _content_type_to_extension("image/jpeg") == "jpg"

    def test_webp_extension(self):
        assert _content_type_to_extension("image/webp") == "webp"

    def test_unknown_defaults_to_png(self):
        assert _content_type_to_extension("image/bmp") == "png"
