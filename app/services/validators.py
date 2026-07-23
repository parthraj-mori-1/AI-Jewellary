"""Image and input validation utilities for the AI Jewelry Design Assistant."""

from io import BytesIO

from fastapi import HTTPException, UploadFile
from PIL import Image

# Supported image content types for upload validation
SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

# Maximum allowed file size: 10 MB
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024


async def validate_image_upload(
    file: UploadFile,
    min_resolution: tuple[int, int] = (500, 500),
) -> None:
    """Validate an uploaded image file for content type, size, and resolution.

    Reads the file content, performs all validations, then seeks back to the
    start so the file can be read again downstream.

    Args:
        file: The FastAPI UploadFile object to validate.
        min_resolution: Minimum (width, height) in pixels. Defaults to (500, 500).

    Raises:
        HTTPException: 415 if content type is unsupported.
        HTTPException: 413 if file exceeds 10 MB.
        HTTPException: 400 if image resolution is below the minimum.
    """
    # Validate content type
    content_type = file.content_type or ""
    if content_type not in SUPPORTED_IMAGE_TYPES:
        raise HTTPException(
            status_code=415,
            detail={
                "error": {
                    "code": "UNSUPPORTED_MEDIA_TYPE",
                    "message": f"Unsupported image format: '{content_type}'.",
                    "details": {
                        "field": "file",
                        "reason": (
                            f"Content type '{content_type}' is not supported. "
                            f"Accepted formats are JPEG, PNG, and WebP."
                        ),
                        "suggestion": "Please upload an image in JPEG, PNG, or WebP format.",
                    },
                }
            },
        )

    # Read file bytes for size and resolution checks
    image_bytes = await file.read()

    # Validate file size
    if len(image_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail={
                "error": {
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": "Uploaded file exceeds the maximum allowed size of 10 MB.",
                    "details": {
                        "field": "file",
                        "reason": (
                            f"File size is {len(image_bytes) / (1024 * 1024):.2f} MB, "
                            f"which exceeds the 10 MB limit."
                        ),
                        "suggestion": "Please reduce the file size to 10 MB or less and try again.",
                    },
                }
            },
        )

    # Validate image resolution
    validate_image_bytes(image_bytes, content_type, min_resolution)

    # Seek back to start so the file can be read again by downstream handlers
    await file.seek(0)


def validate_image_bytes(
    image_bytes: bytes,
    content_type: str,
    min_resolution: tuple[int, int] = (500, 500),
) -> None:
    """Validate image bytes for content type and resolution.

    This is a reusable helper that validates raw image bytes without requiring
    a FastAPI UploadFile object.

    Args:
        image_bytes: Raw bytes of the image to validate.
        content_type: The MIME content type of the image.
        min_resolution: Minimum (width, height) in pixels. Defaults to (500, 500).

    Raises:
        HTTPException: 415 if content type is unsupported.
        HTTPException: 400 if image cannot be opened or resolution is below minimum.
    """
    # Validate content type
    if content_type not in SUPPORTED_IMAGE_TYPES:
        raise HTTPException(
            status_code=415,
            detail={
                "error": {
                    "code": "UNSUPPORTED_MEDIA_TYPE",
                    "message": f"Unsupported image format: '{content_type}'.",
                    "details": {
                        "field": "image",
                        "reason": (
                            f"Content type '{content_type}' is not supported. "
                            f"Accepted formats are JPEG, PNG, and WebP."
                        ),
                        "suggestion": "Please provide an image in JPEG, PNG, or WebP format.",
                    },
                }
            },
        )

    # Attempt to open the image and check resolution
    try:
        image = Image.open(BytesIO(image_bytes))
        width, height = image.size
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "INVALID_IMAGE",
                    "message": "The uploaded file could not be read as a valid image.",
                    "details": {
                        "field": "image",
                        "reason": "The file appears to be corrupted or is not a valid image.",
                        "suggestion": "Please upload a valid JPEG, PNG, or WebP image file.",
                    },
                }
            },
        )

    min_width, min_height = min_resolution
    if width < min_width or height < min_height:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "RESOLUTION_TOO_LOW",
                    "message": (
                        f"Image resolution {width}×{height} is below the minimum "
                        f"requirement of {min_width}×{min_height} pixels."
                    ),
                    "details": {
                        "field": "image",
                        "reason": (
                            f"The image is {width}×{height} pixels, but a minimum of "
                            f"{min_width}×{min_height} pixels is required."
                        ),
                        "suggestion": (
                            f"Please upload an image with a resolution of at least "
                            f"{min_width}×{min_height} pixels."
                        ),
                    },
                }
            },
        )


def validate_text_prompt(text: str) -> None:
    """Validate text prompt length (10-1000 characters).

    Raises HTTPException(400) if invalid with error message
    indicating the acceptable length range.
    """
    if len(text) < 10:
        raise HTTPException(
            status_code=400,
            detail="Text description must be between 10 and 1000 characters. Your input is too short.",
        )
    if len(text) > 1000:
        raise HTTPException(
            status_code=400,
            detail="Text description must be between 10 and 1000 characters. Your input is too long.",
        )
