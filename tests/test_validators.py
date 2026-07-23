"""Unit tests for image upload validation."""

import io
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from PIL import Image

from app.services.validators import (
    MAX_FILE_SIZE_BYTES,
    SUPPORTED_IMAGE_TYPES,
    validate_image_bytes,
    validate_image_upload,
)


def _create_image_bytes(width: int, height: int, fmt: str = "PNG") -> bytes:
    """Helper to create valid image bytes with given dimensions."""
    img = Image.new("RGB", (width, height), color="red")
    buffer = io.BytesIO()
    img.save(buffer, format=fmt)
    return buffer.getvalue()


def _make_upload_file(
    content: bytes,
    content_type: str = "image/png",
    filename: str = "test.png",
) -> MagicMock:
    """Create a mock UploadFile-like object."""
    file = MagicMock()
    file.content_type = content_type
    file.filename = filename
    file.read = AsyncMock(return_value=content)
    file.seek = AsyncMock()
    return file


# --- validate_image_upload tests ---


@pytest.mark.asyncio
async def test_validate_image_upload_valid_png():
    """Valid PNG image with sufficient resolution passes validation."""
    image_bytes = _create_image_bytes(800, 600)
    file = _make_upload_file(image_bytes, content_type="image/png")

    # Should not raise
    await validate_image_upload(file)
    file.seek.assert_called_once_with(0)


@pytest.mark.asyncio
async def test_validate_image_upload_valid_jpeg():
    """Valid JPEG image passes validation."""
    image_bytes = _create_image_bytes(500, 500, fmt="JPEG")
    file = _make_upload_file(image_bytes, content_type="image/jpeg")

    await validate_image_upload(file)
    file.seek.assert_called_once_with(0)


@pytest.mark.asyncio
async def test_validate_image_upload_valid_webp():
    """Valid WebP image passes validation."""
    image_bytes = _create_image_bytes(1024, 768, fmt="WEBP")
    file = _make_upload_file(image_bytes, content_type="image/webp")

    await validate_image_upload(file)
    file.seek.assert_called_once_with(0)


@pytest.mark.asyncio
async def test_validate_image_upload_unsupported_content_type():
    """Unsupported content type raises 415."""
    image_bytes = _create_image_bytes(800, 600)
    file = _make_upload_file(image_bytes, content_type="image/bmp")

    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file)

    assert exc_info.value.status_code == 415
    assert "UNSUPPORTED_MEDIA_TYPE" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_validate_image_upload_file_too_large():
    """File exceeding 10 MB raises 413."""
    # Create a file just over 10 MB
    large_bytes = b"\x00" * (MAX_FILE_SIZE_BYTES + 1)
    # Wrap in a valid PNG header by using a real but small image then padding
    image_bytes = _create_image_bytes(500, 500)
    oversized = image_bytes + b"\x00" * (MAX_FILE_SIZE_BYTES + 1 - len(image_bytes))

    file = _make_upload_file(oversized, content_type="image/png")

    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file)

    assert exc_info.value.status_code == 413
    assert "PAYLOAD_TOO_LARGE" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_validate_image_upload_resolution_too_low():
    """Image below minimum resolution raises 400."""
    image_bytes = _create_image_bytes(400, 400)
    file = _make_upload_file(image_bytes, content_type="image/png")

    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file)

    assert exc_info.value.status_code == 400
    assert "RESOLUTION_TOO_LOW" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_validate_image_upload_width_below_minimum():
    """Image with width below minimum but height above still fails."""
    image_bytes = _create_image_bytes(499, 600)
    file = _make_upload_file(image_bytes, content_type="image/png")

    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file)

    assert exc_info.value.status_code == 400
    assert "RESOLUTION_TOO_LOW" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_validate_image_upload_height_below_minimum():
    """Image with height below minimum but width above still fails."""
    image_bytes = _create_image_bytes(600, 499)
    file = _make_upload_file(image_bytes, content_type="image/png")

    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file)

    assert exc_info.value.status_code == 400
    assert "RESOLUTION_TOO_LOW" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_validate_image_upload_custom_min_resolution():
    """Custom min_resolution parameter is respected."""
    image_bytes = _create_image_bytes(512, 512)
    file = _make_upload_file(image_bytes, content_type="image/png")

    # Should pass with default (500, 500)
    await validate_image_upload(file, min_resolution=(500, 500))

    # Should fail with higher requirement
    file2 = _make_upload_file(image_bytes, content_type="image/png")
    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file2, min_resolution=(1024, 1024))

    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_validate_image_upload_exact_minimum_resolution():
    """Image at exactly the minimum resolution passes."""
    image_bytes = _create_image_bytes(500, 500)
    file = _make_upload_file(image_bytes, content_type="image/png")

    await validate_image_upload(file)
    file.seek.assert_called_once_with(0)


@pytest.mark.asyncio
async def test_validate_image_upload_empty_content_type():
    """Empty/None content type raises 415."""
    image_bytes = _create_image_bytes(800, 600)
    file = _make_upload_file(image_bytes, content_type="")

    with pytest.raises(HTTPException) as exc_info:
        await validate_image_upload(file)

    assert exc_info.value.status_code == 415


# --- validate_image_bytes tests ---


def test_validate_image_bytes_valid():
    """Valid image bytes with good resolution passes."""
    image_bytes = _create_image_bytes(600, 600)
    # Should not raise
    validate_image_bytes(image_bytes, "image/png")


def test_validate_image_bytes_unsupported_type():
    """Unsupported content type raises 415."""
    image_bytes = _create_image_bytes(600, 600)

    with pytest.raises(HTTPException) as exc_info:
        validate_image_bytes(image_bytes, "image/gif")

    assert exc_info.value.status_code == 415


def test_validate_image_bytes_low_resolution():
    """Image below minimum resolution raises 400."""
    image_bytes = _create_image_bytes(200, 200)

    with pytest.raises(HTTPException) as exc_info:
        validate_image_bytes(image_bytes, "image/png")

    assert exc_info.value.status_code == 400
    assert "RESOLUTION_TOO_LOW" in str(exc_info.value.detail)


def test_validate_image_bytes_corrupt_image():
    """Corrupt/invalid image data raises 400."""
    garbage_bytes = b"this is not an image"

    with pytest.raises(HTTPException) as exc_info:
        validate_image_bytes(garbage_bytes, "image/png")

    assert exc_info.value.status_code == 400
    assert "INVALID_IMAGE" in str(exc_info.value.detail)


def test_validate_image_bytes_custom_resolution():
    """Custom min_resolution works for validate_image_bytes."""
    image_bytes = _create_image_bytes(512, 512)

    # Should pass with 512x512 requirement
    validate_image_bytes(image_bytes, "image/png", min_resolution=(512, 512))

    # Should fail with 1024x1024 requirement
    with pytest.raises(HTTPException) as exc_info:
        validate_image_bytes(image_bytes, "image/png", min_resolution=(1024, 1024))

    assert exc_info.value.status_code == 400


def test_validate_image_bytes_error_message_includes_dimensions():
    """Error message includes actual and required dimensions."""
    image_bytes = _create_image_bytes(300, 400)

    with pytest.raises(HTTPException) as exc_info:
        validate_image_bytes(image_bytes, "image/jpeg", min_resolution=(500, 500))

    detail_str = str(exc_info.value.detail)
    assert "300" in detail_str
    assert "400" in detail_str
    assert "500" in detail_str


# --- validate_text_prompt tests ---

from app.services.validators import validate_text_prompt


class TestValidateTextPrompt:
    """Tests for text prompt length validation (10-1000 characters)."""

    def test_valid_minimum_length(self):
        """Text with exactly 10 characters should pass."""
        validate_text_prompt("a" * 10)  # Should not raise

    def test_valid_maximum_length(self):
        """Text with exactly 1000 characters should pass."""
        validate_text_prompt("a" * 1000)  # Should not raise

    def test_valid_mid_range_length(self):
        """Text with length in the middle of the range should pass."""
        validate_text_prompt("Design a gold necklace with ruby stones")

    def test_too_short_raises_400(self):
        """Text shorter than 10 characters should raise HTTPException 400."""
        with pytest.raises(HTTPException) as exc_info:
            validate_text_prompt("short")
        assert exc_info.value.status_code == 400
        assert "between 10 and 1000 characters" in exc_info.value.detail
        assert "too short" in exc_info.value.detail

    def test_empty_string_raises_400(self):
        """Empty string should raise HTTPException 400."""
        with pytest.raises(HTTPException) as exc_info:
            validate_text_prompt("")
        assert exc_info.value.status_code == 400
        assert "too short" in exc_info.value.detail

    def test_too_long_raises_400(self):
        """Text longer than 1000 characters should raise HTTPException 400."""
        with pytest.raises(HTTPException) as exc_info:
            validate_text_prompt("a" * 1001)
        assert exc_info.value.status_code == 400
        assert "between 10 and 1000 characters" in exc_info.value.detail
        assert "too long" in exc_info.value.detail

    def test_nine_characters_raises_400(self):
        """Text with exactly 9 characters should raise HTTPException 400."""
        with pytest.raises(HTTPException) as exc_info:
            validate_text_prompt("a" * 9)
        assert exc_info.value.status_code == 400
