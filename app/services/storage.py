"""S3 storage service for image upload, retrieval, and thumbnail generation."""

import uuid
from io import BytesIO

import boto3
from botocore.config import Config as BotoConfig
from PIL import Image

from app.config.settings import Settings


# Supported image categories for bucket organization
VALID_CATEGORIES = {"uploads", "designs", "materials", "accessories", "tryon"}


class S3StorageService:
    """Service for managing image storage in S3."""

    def __init__(self, settings: Settings):
        self._settings = settings

        if settings.aws_profile:
            session = boto3.Session(
                profile_name=settings.aws_profile,
                region_name=settings.aws_region,
            )
        elif settings.aws_access_key_id and settings.aws_secret_access_key:
            session = boto3.Session(
                region_name=settings.aws_region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
                aws_session_token=settings.aws_session_token or None,
            )
        else:
            session = boto3.Session(region_name=settings.aws_region)

        self._s3_client = session.client(
            "s3",
            region_name=settings.aws_region,
            config=BotoConfig(signature_version="s3v4"),
        )
        self._bucket_name = settings.s3_bucket_name
        self._presigned_url_expiry = settings.s3_presigned_url_expiry

    async def upload_image(
        self,
        user_id: str,
        category: str,
        image_bytes: bytes,
        content_type: str = "image/png",
    ) -> str:
        """Upload image to S3 and return the key.

        Organizes images in the bucket as: users/{user_id}/{category}/{uuid}.{ext}

        Args:
            user_id: The authenticated user's ID.
            category: One of uploads, designs, materials, accessories, tryon.
            image_bytes: Raw image bytes to upload.
            content_type: MIME type of the image (image/png, image/jpeg, image/webp).

        Returns:
            The S3 object key for the uploaded image.

        Raises:
            ValueError: If the category is not supported.
        """
        if category not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category '{category}'. Must be one of: {', '.join(sorted(VALID_CATEGORIES))}"
            )

        extension = _content_type_to_extension(content_type)
        file_name = f"{uuid.uuid4()}.{extension}"
        key = f"users/{user_id}/{category}/{file_name}"

        self._s3_client.put_object(
            Bucket=self._bucket_name,
            Key=key,
            Body=image_bytes,
            ContentType=content_type,
        )

        return key

    async def get_presigned_url(self, key: str) -> str:
        """Generate a time-limited presigned URL for the given S3 key.

        Args:
            key: The S3 object key.

        Returns:
            A presigned URL string valid for the configured expiry duration.
        """
        url = self._s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket_name, "Key": key},
            ExpiresIn=self._presigned_url_expiry,
        )
        return url

    async def download_image(self, key: str) -> bytes:
        """Download image bytes from S3 by key.

        Args:
            key: The S3 object key.

        Returns:
            Raw bytes of the stored image.

        Raises:
            ValueError: If the key does not exist in the bucket.
        """
        try:
            response = self._s3_client.get_object(
                Bucket=self._bucket_name,
                Key=key,
            )
            return response["Body"].read()
        except self._s3_client.exceptions.NoSuchKey:
            raise ValueError(f"Image not found in storage: {key}")

    async def generate_thumbnail(
        self, image_bytes: bytes, size: tuple[int, int] = (256, 256)
    ) -> bytes:
        """Generate a thumbnail from image bytes using Pillow.

        Args:
            image_bytes: Raw image bytes of the source image.
            size: Target thumbnail dimensions (width, height). Defaults to (256, 256).

        Returns:
            PNG-encoded bytes of the resized thumbnail.
        """
        image = Image.open(BytesIO(image_bytes))
        image.thumbnail(size, Image.LANCZOS)

        # Convert to RGB if necessary (handles RGBA, palette modes, etc.)
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGB")

        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    async def upload_with_thumbnail(
        self,
        user_id: str,
        category: str,
        image_bytes: bytes,
        content_type: str = "image/png",
    ) -> tuple[str, str]:
        """Upload an image and its thumbnail, returning both keys.

        Args:
            user_id: The authenticated user's ID.
            category: Storage category (uploads, designs, materials, accessories, tryon).
            image_bytes: Raw image bytes to upload.
            content_type: MIME type of the image.

        Returns:
            A tuple of (image_key, thumbnail_key).
        """
        image_key = await self.upload_image(user_id, category, image_bytes, content_type)

        thumbnail_bytes = await self.generate_thumbnail(image_bytes)
        thumbnail_key = await self.upload_image(
            user_id, category, thumbnail_bytes, "image/png"
        )

        return image_key, thumbnail_key

    async def get_sample_images(self) -> list[dict]:
        """List pre-loaded sample gallery images from the samples/ prefix.

        Returns:
            A list of dicts with 'key' and 'url' for each sample image.
        """
        response = self._s3_client.list_objects_v2(
            Bucket=self._bucket_name,
            Prefix="samples/",
        )

        samples = []
        for obj in response.get("Contents", []):
            key = obj["Key"]
            # Skip the prefix-only entry (directory marker)
            if key == "samples/":
                continue
            url = await self.get_presigned_url(key)
            samples.append({"key": key, "url": url})

        return samples


def _content_type_to_extension(content_type: str) -> str:
    """Map content type to file extension.

    Args:
        content_type: The MIME type string.

    Returns:
        The file extension (without dot).
    """
    mapping = {
        "image/png": "png",
        "image/jpeg": "jpg",
        "image/webp": "webp",
    }
    return mapping.get(content_type, "png")
