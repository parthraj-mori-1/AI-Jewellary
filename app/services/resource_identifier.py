"""Resource identifier service using Bedrock vision model (Claude 3 Haiku)."""

import base64
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError, ReadTimeoutError

from app.config.settings import get_settings
from app.models.enums import ResourceType
from app.models.resource import IdentifiedResource, ResourceIdentificationResponse

logger = logging.getLogger(__name__)

# Confidence threshold below which a resource is marked unidentified
CONFIDENCE_THRESHOLD = 0.7

# Timeout for resource identification (seconds)
IDENTIFICATION_TIMEOUT = 20

# Maximum retries for the vision model invocation
MAX_RETRIES = 2

# Backoff base in seconds
BACKOFF_BASE = 2

# Claude 3 Haiku model ID on Bedrock
VISION_MODEL_ID = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"

# Structured prompt for resource identification
RESOURCE_IDENTIFICATION_PROMPT = """Analyze this jewelry design image and identify all materials, gemstones, and diamonds visible in the design.

For each identified resource, provide:
1. name: The specific material name (e.g., "Yellow Gold", "Ruby", "Diamond", "Silver", "Platinum")
2. type: One of "metal", "gemstone", or "diamond"
3. confidence: A confidence score between 0.0 and 1.0
4. For metals: estimated_weight_grams as a range [min, max] in grams
5. For gemstones and diamonds: estimated_carat as a range [min, max] in carats

Respond ONLY with a valid JSON object in this exact format:
{
  "resources": [
    {
      "name": "Yellow Gold",
      "type": "metal",
      "confidence": 0.92,
      "estimated_weight_grams": [5.0, 8.0],
      "estimated_carat": null
    },
    {
      "name": "Ruby",
      "type": "gemstone",
      "confidence": 0.85,
      "estimated_weight_grams": null,
      "estimated_carat": [0.5, 1.2]
    }
  ]
}

Do not include any text outside the JSON object."""


class ResourceIdentificationError(Exception):
    """Raised when resource identification fails."""

    pass


class ResourceIdentificationTimeoutError(ResourceIdentificationError):
    """Raised when resource identification exceeds the timeout."""

    pass


class ResourceIdentifierService:
    """Service for identifying materials, gems, and metals in jewelry design images.

    Uses AWS Bedrock Claude 3 Haiku vision model to analyze design images
    and identify resources with confidence scores.
    """

    def __init__(self) -> None:
        settings = get_settings()

        session_kwargs: dict[str, Any] = {
            "region_name": settings.bedrock_region,
        }
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key

        session = boto3.Session(**session_kwargs)
        self._client = session.client(
            "bedrock-runtime",
            config=boto3.session.Config(
                read_timeout=IDENTIFICATION_TIMEOUT,
                connect_timeout=IDENTIFICATION_TIMEOUT,
            ),
        )

    def identify_resources(
        self,
        design_image_id: str,
        image_bytes: bytes,
        user_id: str,
        session_id: str,
        media_type: str = "image/png",
    ) -> ResourceIdentificationResponse:
        """Analyze a jewelry design image and identify materials, gems, and metals.

        Args:
            design_image_id: The unique identifier of the design image.
            image_bytes: Raw bytes of the design image to analyze.
            user_id: The authenticated user's ID.
            session_id: The current session ID.
            media_type: MIME type of the image (default: image/png).

        Returns:
            ResourceIdentificationResponse with identified resources.

        Raises:
            ResourceIdentificationTimeoutError: If analysis exceeds 20s after retries.
            ResourceIdentificationError: If analysis fails for other reasons.
        """
        request_body = self._build_request(image_bytes, media_type)
        response_text = self._invoke_with_retry(request_body)
        resources = self._parse_response(response_text)

        return ResourceIdentificationResponse(
            design_image_id=design_image_id,
            resources=resources,
            analysis_timestamp=datetime.now(timezone.utc),
        )

    def _build_request(self, image_bytes: bytes, media_type: str) -> dict[str, Any]:
        """Construct the Claude 3 Haiku multimodal request payload.

        Args:
            image_bytes: Raw image bytes to encode as base64.
            media_type: MIME type of the image.

        Returns:
            Complete request body dictionary for Bedrock invoke_model.
        """
        image_base64 = base64.b64encode(image_bytes).decode("utf-8")

        return {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 2048,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": image_base64,
                            },
                        },
                        {
                            "type": "text",
                            "text": RESOURCE_IDENTIFICATION_PROMPT,
                        },
                    ],
                }
            ],
        }

    def _invoke_with_retry(self, request_body: dict[str, Any]) -> str:
        """Invoke Bedrock Claude 3 Haiku with retry logic and 20s timeout.

        Args:
            request_body: The complete request payload.

        Returns:
            The text content from the model response.

        Raises:
            ResourceIdentificationTimeoutError: After all retries exhausted due to timeout.
            ResourceIdentificationError: After all retries exhausted due to other errors.
        """
        last_exception: Exception | None = None

        for attempt in range(MAX_RETRIES):
            try:
                response = self._client.invoke_model(
                    modelId=VISION_MODEL_ID,
                    contentType="application/json",
                    accept="application/json",
                    body=json.dumps(request_body),
                )
                response_body = json.loads(response["body"].read())

                # Extract text content from Claude response
                content = response_body.get("content", [])
                for block in content:
                    if block.get("type") == "text":
                        return block.get("text", "")

                raise ResourceIdentificationError(
                    "No text content in model response."
                )

            except ReadTimeoutError as e:
                last_exception = e
                logger.warning(
                    "Resource identification timeout on attempt %d/%d: %s",
                    attempt + 1,
                    MAX_RETRIES,
                    str(e),
                )
                if attempt < MAX_RETRIES - 1:
                    self._wait_backoff(attempt)

            except ClientError as e:
                last_exception = e
                error_code = e.response.get("Error", {}).get("Code", "")
                error_message = e.response.get("Error", {}).get("Message", str(e))
                logger.warning(
                    "Bedrock error on attempt %d/%d: %s - %s",
                    attempt + 1,
                    MAX_RETRIES,
                    error_code,
                    error_message,
                )
                if attempt < MAX_RETRIES - 1:
                    self._wait_backoff(attempt)

            except ResourceIdentificationError:
                raise

            except Exception as e:
                last_exception = e
                logger.warning(
                    "Unexpected error on attempt %d/%d: %s",
                    attempt + 1,
                    MAX_RETRIES,
                    str(e),
                )
                if attempt < MAX_RETRIES - 1:
                    self._wait_backoff(attempt)

        # All retries exhausted
        if isinstance(last_exception, ReadTimeoutError):
            raise ResourceIdentificationTimeoutError(
                f"Resource identification timed out after {MAX_RETRIES} attempts "
                f"(timeout: {IDENTIFICATION_TIMEOUT}s). "
                "You may retry or manually specify resources."
            ) from last_exception

        raise ResourceIdentificationError(
            f"Resource identification failed after {MAX_RETRIES} attempts: "
            f"{str(last_exception)}"
        ) from last_exception

    def _wait_backoff(self, attempt: int) -> None:
        """Wait with exponential backoff.

        Args:
            attempt: Zero-based attempt index.
        """
        wait_time = BACKOFF_BASE ** (attempt + 1)
        logger.info("Retrying resource identification in %ds...", wait_time)
        time.sleep(wait_time)

    def _parse_response(self, response_text: str) -> list[IdentifiedResource]:
        """Parse the model response text into IdentifiedResource objects.

        Handles JSON extraction, validation, and confidence threshold logic.

        Args:
            response_text: Raw text response from Claude 3 Haiku.

        Returns:
            List of IdentifiedResource objects.

        Raises:
            ResourceIdentificationError: If the response cannot be parsed.
        """
        try:
            # Try to extract JSON from the response text
            json_str = self._extract_json(response_text)
            data = json.loads(json_str)
        except (json.JSONDecodeError, ValueError) as e:
            raise ResourceIdentificationError(
                f"Failed to parse model response as JSON: {str(e)}"
            ) from e

        resources_data = data.get("resources", [])
        if not isinstance(resources_data, list):
            raise ResourceIdentificationError(
                "Invalid response format: 'resources' field is not a list."
            )

        resources: list[IdentifiedResource] = []
        for item in resources_data:
            try:
                resource = self._parse_single_resource(item)
                resources.append(resource)
            except (KeyError, ValueError, TypeError) as e:
                logger.warning(
                    "Skipping invalid resource entry: %s - Error: %s",
                    item,
                    str(e),
                )
                continue

        return resources

    def _extract_json(self, text: str) -> str:
        """Extract JSON object from text that may contain surrounding content.

        Args:
            text: Raw text that should contain a JSON object.

        Returns:
            The extracted JSON string.

        Raises:
            ValueError: If no valid JSON object can be found.
        """
        text = text.strip()

        # If it starts with {, try parsing directly
        if text.startswith("{"):
            return text

        # Try to find JSON object within the text
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            return text[start : end + 1]

        raise ValueError("No JSON object found in response text.")

    def _parse_single_resource(self, item: dict[str, Any]) -> IdentifiedResource:
        """Parse a single resource item from the model response.

        Applies confidence threshold logic and assigns correct measurement fields
        based on resource type.

        Args:
            item: Dictionary with resource data from the model.

        Returns:
            An IdentifiedResource instance.

        Raises:
            KeyError: If required fields are missing.
            ValueError: If field values are invalid.
        """
        name = str(item["name"])
        type_str = str(item["type"]).lower()

        # Map the type string to ResourceType enum
        type_mapping = {
            "metal": ResourceType.METAL,
            "gemstone": ResourceType.GEMSTONE,
            "diamond": ResourceType.DIAMOND,
        }
        if type_str not in type_mapping:
            raise ValueError(f"Unknown resource type: {type_str}")
        resource_type = type_mapping[type_str]

        # Parse confidence score
        confidence = float(item.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))  # Clamp to [0, 1]

        # Determine is_unidentified based on confidence threshold
        is_unidentified = confidence < CONFIDENCE_THRESHOLD

        # Parse measurement fields based on type
        estimated_weight_grams: tuple[float, float] | None = None
        estimated_carat: tuple[float, float] | None = None

        if resource_type == ResourceType.METAL:
            weight_data = item.get("estimated_weight_grams")
            if weight_data and isinstance(weight_data, (list, tuple)) and len(weight_data) == 2:
                min_val = float(weight_data[0])
                max_val = float(weight_data[1])
                # Ensure min <= max
                estimated_weight_grams = (min(min_val, max_val), max(min_val, max_val))

        elif resource_type in (ResourceType.GEMSTONE, ResourceType.DIAMOND):
            carat_data = item.get("estimated_carat")
            if carat_data and isinstance(carat_data, (list, tuple)) and len(carat_data) == 2:
                min_val = float(carat_data[0])
                max_val = float(carat_data[1])
                # Ensure min <= max
                estimated_carat = (min(min_val, max_val), max(min_val, max_val))

        return IdentifiedResource(
            name=name,
            type=resource_type,
            confidence=confidence,
            estimated_weight_grams=estimated_weight_grams,
            estimated_carat=estimated_carat,
            is_unidentified=is_unidentified,
        )
