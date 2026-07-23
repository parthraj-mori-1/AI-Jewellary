"""AWS Bedrock client wrapper for Stability AI image generation models."""

import base64
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import boto3
from botocore.exceptions import ClientError, ReadTimeoutError

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class BedrockTimeoutError(Exception):
    """Raised when Bedrock invocation exceeds the configured timeout."""

    pass


class BedrockContentFilterError(Exception):
    """Raised when Bedrock rejects input due to content filtering."""

    pass


class BedrockServiceError(Exception):
    """Raised when Bedrock returns a service-level error."""

    pass


class BedrockImageClient:
    """Client wrapper for AWS Bedrock Stability AI image generation models.

    Supports two models:
    - Stable Image Ultra v1 (text-to-image): High-quality generation from text prompts.
    - Stable Image Control Structure v1 (image-to-image): Structure-preserving generation.

    Handles request construction, exponential backoff retries,
    and raw-bytes response parsing.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self._text_to_image_model = settings.bedrock_text_to_image_model
        self._structure_model = settings.bedrock_structure_model
        self._max_retries = settings.bedrock_max_retries
        self._backoff_base = settings.bedrock_backoff_base
        self._timeout = settings.bedrock_timeout

        session_kwargs: dict[str, Any] = {
            "region_name": settings.bedrock_region,
        }
        if settings.aws_profile:
            session_kwargs["profile_name"] = settings.aws_profile
        elif settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
            if settings.aws_session_token:
                session_kwargs["aws_session_token"] = settings.aws_session_token

        session = boto3.Session(**session_kwargs)
        self._client = session.client(
            "bedrock-runtime",
            config=boto3.session.Config(
                read_timeout=self._timeout,
                connect_timeout=self._timeout,
            ),
        )

    def generate_from_text(self, prompt: str, num_images: int = 4) -> list[bytes]:
        """Generate images from text using Stable Image Ultra.

        Calls the model num_images times since it generates 1 image per call.
        Calls are made concurrently using a thread pool for better performance.

        Args:
            prompt: Text description of the desired image.
            num_images: Number of images to generate (default 4).

        Returns:
            List of raw image bytes (PNG format).

        Raises:
            BedrockTimeoutError: If requests time out after all retries.
            BedrockContentFilterError: If content is filtered by the model.
            BedrockServiceError: If a service-level error occurs after all retries.
        """
        request_body = {
            "prompt": prompt,
            "mode": "text-to-image",
            "aspect_ratio": "1:1",
            "output_format": "png",
        }

        results: list[bytes] = []

        with ThreadPoolExecutor(max_workers=min(num_images, 4)) as executor:
            futures = [
                executor.submit(
                    self._invoke_with_retry,
                    self._text_to_image_model,
                    request_body,
                )
                for _ in range(num_images)
            ]
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except Exception as e:
                    logger.warning("One image generation failed: %s", str(e))

        if not results:
            raise BedrockServiceError("All image generation attempts failed.")

        return results

    def generate_from_structure(
        self, prompt: str, image: bytes, control_strength: float = 0.7
    ) -> bytes:
        """Generate image preserving structure using Stable Image Control.

        Used for sketch-to-design and material changes where the spatial
        structure of the input should be preserved.

        Args:
            prompt: Text description of the desired output.
            image: Raw image bytes of the source/structure image.
            control_strength: How strongly to preserve structure (0.0-1.0).
                Higher values = more structural fidelity.

        Returns:
            Raw image bytes (PNG format).

        Raises:
            BedrockTimeoutError: If the request times out after all retries.
            BedrockContentFilterError: If content is filtered by the model.
            BedrockServiceError: If a service-level error occurs after all retries.
        """
        image_b64 = base64.b64encode(image).decode("utf-8")

        request_body = {
            "prompt": prompt,
            "image": image_b64,
            "control_strength": control_strength,
            "output_format": "png",
        }

        return self._invoke_with_retry(self._structure_model, request_body)

    def _invoke_with_retry(self, model_id: str, request_body: dict[str, Any]) -> bytes:
        """Invoke Bedrock with exponential backoff retry logic.

        Stability AI models return raw image bytes (not JSON), so we set
        accept header to 'image/png' and read the response body as bytes.

        Args:
            model_id: The Bedrock model ID to invoke.
            request_body: The JSON request payload.

        Returns:
            Raw image bytes from the response.

        Raises:
            BedrockTimeoutError: After all retries exhausted due to timeouts.
            BedrockContentFilterError: Immediately on content filter errors.
            BedrockServiceError: After all retries exhausted due to service errors.
        """
        last_exception: Exception | None = None

        for attempt in range(self._max_retries):
            try:
                response = self._client.invoke_model(
                    modelId=model_id,
                    contentType="application/json",
                    accept="application/json",
                    body=json.dumps(request_body),
                )
                # Stability AI on Bedrock returns JSON with base64 image
                response_body = json.loads(response["body"].read())

                # Extract image from response
                # Format: {"images": ["base64..."], "seeds": [...]}
                # or: {"image": "base64..."}
                image_data = None
                if "images" in response_body:
                    image_data = base64.b64decode(response_body["images"][0])
                elif "image" in response_body:
                    image_data = base64.b64decode(response_body["image"])
                else:
                    raise BedrockServiceError(
                        f"Unexpected response format: {list(response_body.keys())}"
                    )

                if not image_data:
                    raise BedrockServiceError(
                        "Empty image data received from Stability AI model."
                    )

                return image_data

            except ReadTimeoutError as e:
                last_exception = e
                logger.warning(
                    "Bedrock timeout on attempt %d/%d for model %s: %s",
                    attempt + 1,
                    self._max_retries,
                    model_id,
                    str(e),
                )
                if attempt < self._max_retries - 1:
                    self._wait_backoff(attempt)

            except ClientError as e:
                error_code = e.response.get("Error", {}).get("Code", "")
                error_message = e.response.get("Error", {}).get("Message", str(e))

                # Content filter errors should not be retried
                if error_code in (
                    "ValidationException",
                    "AccessDeniedException",
                ) and "content" in error_message.lower():
                    raise BedrockContentFilterError(
                        f"Content filtered by model: {error_message}"
                    ) from e

                last_exception = e
                logger.warning(
                    "Bedrock service error on attempt %d/%d for model %s: %s - %s",
                    attempt + 1,
                    self._max_retries,
                    model_id,
                    error_code,
                    error_message,
                )
                if attempt < self._max_retries - 1:
                    self._wait_backoff(attempt)

            except BedrockServiceError:
                raise

            except Exception as e:
                last_exception = e
                logger.warning(
                    "Unexpected error on attempt %d/%d for model %s: %s",
                    attempt + 1,
                    self._max_retries,
                    model_id,
                    str(e),
                )
                if attempt < self._max_retries - 1:
                    self._wait_backoff(attempt)

        # All retries exhausted
        if isinstance(last_exception, ReadTimeoutError):
            raise BedrockTimeoutError(
                f"Bedrock request timed out after {self._max_retries} attempts "
                f"(timeout: {self._timeout}s)"
            ) from last_exception

        raise BedrockServiceError(
            f"Bedrock service error after {self._max_retries} attempts: "
            f"{str(last_exception)}"
        ) from last_exception

    def _wait_backoff(self, attempt: int) -> None:
        """Wait with exponential backoff.

        Args:
            attempt: Zero-based attempt index.
        """
        wait_time = self._backoff_base ** (attempt + 1)
        logger.info("Retrying in %ds...", wait_time)
        time.sleep(wait_time)
