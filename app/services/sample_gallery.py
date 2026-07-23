"""Sample gallery service for pre-loaded jewelry sample images."""

import os
from pathlib import PurePosixPath

from app.config.settings import Settings
from app.services.storage import S3StorageService


class SampleGalleryService:
    """Service for managing and retrieving pre-loaded sample gallery images.

    Samples are stored in the S3 bucket under the `samples/` prefix.
    Filenames follow the convention: {jewelry_type}_{number}.{ext}
    (e.g., necklace_01.jpg, ring_02.png, bangle_01.webp).
    """

    def __init__(self, settings: Settings):
        self._storage = S3StorageService(settings)
        self._settings = settings
        self._cache: list[dict] | None = None

    async def get_samples(self) -> list[dict]:
        """Get pre-loaded sample gallery images.

        Returns a cached list of sample image metadata. The cache is populated
        on first call and reused for subsequent calls since sample images
        don't change frequently.

        Returns:
            List of dicts, each containing:
            - id: str (filename without extension, e.g. "necklace_01")
            - image_url: str (presigned URL for the sample image)
            - jewelry_type: str (parsed from filename, e.g. "necklace")
        """
        if self._cache is not None:
            return self._cache

        samples = await self._fetch_samples_from_s3()
        self._cache = samples
        return samples

    async def _fetch_samples_from_s3(self) -> list[dict]:
        """Fetch sample image metadata from the S3 samples/ prefix.

        Lists all objects under the `samples/` prefix, parses their filenames
        to extract jewelry type, and generates presigned URLs for each.

        Returns:
            List of sample metadata dicts.
        """
        response = self._storage._s3_client.list_objects_v2(
            Bucket=self._storage._bucket_name,
            Prefix="samples/",
        )

        samples = []
        for obj in response.get("Contents", []):
            key = obj["Key"]

            # Skip the prefix-only directory marker
            if key == "samples/" or key.endswith("/"):
                continue

            # Extract filename without path and extension
            filename = PurePosixPath(key).name
            file_stem = PurePosixPath(filename).stem

            # Parse jewelry type from filename convention: {type}_{number}.{ext}
            jewelry_type = self._parse_jewelry_type(file_stem)

            # Generate presigned URL
            image_url = await self._storage.get_presigned_url(key)

            samples.append({
                "id": file_stem,
                "image_url": image_url,
                "jewelry_type": jewelry_type,
            })

        return samples

    def _parse_jewelry_type(self, file_stem: str) -> str:
        """Parse the jewelry type from a filename stem.

        Expects the convention: {type}_{number} (e.g., "necklace_01", "ear_bali_01").
        Splits on the last underscore where the suffix is numeric to extract the type.

        Args:
            file_stem: The filename without extension (e.g. "necklace_01").

        Returns:
            The jewelry type string (e.g. "necklace", "ear_bali").
        """
        # Split from the right on underscore; if the last part is numeric,
        # everything before it is the type
        parts = file_stem.rsplit("_", 1)
        if len(parts) == 2 and parts[1].isdigit():
            return parts[0]
        # Fallback: return the full stem if it doesn't match the convention
        return file_stem

    def clear_cache(self) -> None:
        """Clear the cached sample list, forcing a refresh on next call."""
        self._cache = None
