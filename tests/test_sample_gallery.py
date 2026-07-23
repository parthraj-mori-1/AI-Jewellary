"""Tests for the SampleGalleryService."""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.services.sample_gallery import SampleGalleryService
from app.config.settings import Settings


@pytest.fixture
def settings():
    """Create test settings."""
    return Settings(
        aws_region="us-east-1",
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
        s3_bucket_name="test-bucket",
    )


@pytest.fixture
def mock_s3_client():
    """Create a mock S3 client."""
    return MagicMock()


@pytest.fixture
def gallery_service(settings, mock_s3_client):
    """Create a SampleGalleryService with mocked S3."""
    with patch("app.services.storage.boto3.client", return_value=mock_s3_client):
        service = SampleGalleryService(settings)
    return service


class TestSampleGalleryService:
    """Tests for SampleGalleryService.get_samples()."""

    @pytest.mark.asyncio
    async def test_get_samples_returns_correct_metadata(self, gallery_service, mock_s3_client):
        """Test that get_samples returns id, image_url, and jewelry_type for each sample."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [
                {"Key": "samples/necklace_01.jpg"},
                {"Key": "samples/ring_02.png"},
                {"Key": "samples/bangle_01.webp"},
            ]
        }
        mock_s3_client.generate_presigned_url.side_effect = [
            "https://s3.example.com/samples/necklace_01.jpg?signed",
            "https://s3.example.com/samples/ring_02.png?signed",
            "https://s3.example.com/samples/bangle_01.webp?signed",
        ]

        samples = await gallery_service.get_samples()

        assert len(samples) == 3
        assert samples[0] == {
            "id": "necklace_01",
            "image_url": "https://s3.example.com/samples/necklace_01.jpg?signed",
            "jewelry_type": "necklace",
        }
        assert samples[1] == {
            "id": "ring_02",
            "image_url": "https://s3.example.com/samples/ring_02.png?signed",
            "jewelry_type": "ring",
        }
        assert samples[2] == {
            "id": "bangle_01",
            "image_url": "https://s3.example.com/samples/bangle_01.webp?signed",
            "jewelry_type": "bangle",
        }

    @pytest.mark.asyncio
    async def test_get_samples_skips_directory_markers(self, gallery_service, mock_s3_client):
        """Test that directory marker entries are skipped."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [
                {"Key": "samples/"},
                {"Key": "samples/subfolder/"},
                {"Key": "samples/necklace_01.jpg"},
            ]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://s3.example.com/signed"

        samples = await gallery_service.get_samples()

        assert len(samples) == 1
        assert samples[0]["id"] == "necklace_01"

    @pytest.mark.asyncio
    async def test_get_samples_returns_empty_list_when_no_contents(self, gallery_service, mock_s3_client):
        """Test that an empty list is returned when there are no samples."""
        mock_s3_client.list_objects_v2.return_value = {}

        samples = await gallery_service.get_samples()

        assert samples == []

    @pytest.mark.asyncio
    async def test_get_samples_caches_results(self, gallery_service, mock_s3_client):
        """Test that subsequent calls use the cached result."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [{"Key": "samples/ring_01.jpg"}]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://s3.example.com/signed"

        # First call fetches from S3
        samples1 = await gallery_service.get_samples()
        # Second call should use cache
        samples2 = await gallery_service.get_samples()

        assert samples1 == samples2
        # list_objects_v2 should only be called once
        assert mock_s3_client.list_objects_v2.call_count == 1

    @pytest.mark.asyncio
    async def test_clear_cache_forces_refresh(self, gallery_service, mock_s3_client):
        """Test that clear_cache forces the next call to re-fetch from S3."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [{"Key": "samples/ring_01.jpg"}]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://s3.example.com/signed"

        await gallery_service.get_samples()
        gallery_service.clear_cache()
        await gallery_service.get_samples()

        # Should be called twice since cache was cleared
        assert mock_s3_client.list_objects_v2.call_count == 2

    @pytest.mark.asyncio
    async def test_parse_jewelry_type_multi_word(self, gallery_service, mock_s3_client):
        """Test parsing jewelry type from multi-word filenames like ear_bali_01."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [
                {"Key": "samples/ear_bali_01.jpg"},
                {"Key": "samples/nose_ring_02.png"},
            ]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://s3.example.com/signed"

        samples = await gallery_service.get_samples()

        # For "ear_bali_01", rsplit("_", 1) gives ["ear_bali", "01"]
        assert samples[0]["jewelry_type"] == "ear_bali"
        assert samples[1]["jewelry_type"] == "nose_ring"

    @pytest.mark.asyncio
    async def test_parse_jewelry_type_no_number_suffix(self, gallery_service, mock_s3_client):
        """Test that filenames without numeric suffix return the full stem."""
        mock_s3_client.list_objects_v2.return_value = {
            "Contents": [{"Key": "samples/custom_design.jpg"}]
        }
        mock_s3_client.generate_presigned_url.return_value = "https://s3.example.com/signed"

        samples = await gallery_service.get_samples()

        # "custom_design" - "design" is not numeric, so the last split doesn't apply
        # rsplit("_", 1) gives ["custom", "design"], "design".isdigit() is False
        # fallback returns the full stem
        assert samples[0]["jewelry_type"] == "custom_design"

    @pytest.mark.asyncio
    async def test_get_samples_uses_samples_prefix(self, gallery_service, mock_s3_client):
        """Test that the S3 list call uses the correct prefix."""
        mock_s3_client.list_objects_v2.return_value = {"Contents": []}

        await gallery_service.get_samples()

        mock_s3_client.list_objects_v2.assert_called_once_with(
            Bucket="test-bucket",
            Prefix="samples/",
        )
