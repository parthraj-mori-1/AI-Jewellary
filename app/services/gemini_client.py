"""Google Gemini client wrapper for virtual try-on image generation."""

import base64
import logging
from typing import Any

import google.generativeai as genai
from google.generativeai.types import GenerateContentResponse

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class GeminiTimeoutError(Exception):
    """Raised when Gemini request exceeds the configured timeout."""

    pass


class GeminiServiceError(Exception):
    """Raised when Gemini returns a service-level error."""

    pass


class GeminiImageClient:
    """Client wrapper for Google Gemini 2.0 Flash image generation.

    Handles multimodal request construction (text + images),
    timeout handling, and response parsing for virtual try-on compositing.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self._model_name = settings.gemini_model
        self._timeout = settings.gemini_timeout

        genai.configure(api_key=settings.gemini_api_key)
        self._model = genai.GenerativeModel(
            model_name=self._model_name,
            generation_config={"response_modalities": ["TEXT", "IMAGE"]},
        )

    def generate_tryon(
        self,
        jewelry_image: bytes,
        user_photo: bytes,
        instruction: str,
    ) -> bytes:
        """Generate a virtual try-on composite image.

        Sends a multimodal request to Gemini with the jewelry image,
        user photo, and text instruction to produce a composite image
        showing the jewelry placed on the user.

        Args:
            jewelry_image: Raw bytes of the jewelry design image.
            user_photo: Raw bytes of the user's photo.
            instruction: Text instruction for jewelry placement
                (e.g., "Place this necklace on the person's neck").

        Returns:
            Raw bytes of the generated composite image.

        Raises:
            GeminiTimeoutError: If the request exceeds the configured timeout.
                Includes a retry suggestion in the error message.
            GeminiServiceError: If Gemini returns an error or unexpected response.
        """
        contents = self._build_contents(jewelry_image, user_photo, instruction)

        try:
            response: GenerateContentResponse = self._model.generate_content(
                contents,
                request_options={"timeout": self._timeout},
            )
        except Exception as e:
            error_message = str(e).lower()
            if "timeout" in error_message or "deadline" in error_message:
                raise GeminiTimeoutError(
                    f"Gemini request timed out after {self._timeout}s. "
                    "Please retry — the service may be temporarily overloaded."
                ) from e
            raise GeminiServiceError(
                f"Gemini service error: {str(e)}"
            ) from e

        return self._parse_response(response)

    def _build_contents(
        self,
        jewelry_image: bytes,
        user_photo: bytes,
        instruction: str,
    ) -> list[Any]:
        """Construct multimodal content parts for the Gemini request.

        Args:
            jewelry_image: Raw bytes of the jewelry image.
            user_photo: Raw bytes of the user photo.
            instruction: Text instruction for compositing.

        Returns:
            List of content parts (text + inline image data).
        """
        jewelry_b64 = base64.b64encode(jewelry_image).decode("utf-8")
        photo_b64 = base64.b64encode(user_photo).decode("utf-8")

        contents = [
            instruction,
            {
                "mime_type": "image/png",
                "data": jewelry_b64,
            },
            {
                "mime_type": "image/jpeg",
                "data": photo_b64,
            },
        ]

        return contents

    def _parse_response(self, response: GenerateContentResponse) -> bytes:
        """Extract composite image bytes from the Gemini response.

        Iterates through response parts to find the generated image data.

        Args:
            response: The Gemini API response object.

        Returns:
            Raw bytes of the composite image.

        Raises:
            GeminiServiceError: If no image is found in the response or
                the response is blocked/empty.
        """
        if not response.candidates:
            raise GeminiServiceError(
                "Gemini returned no candidates. The request may have been "
                "blocked by safety filters."
            )

        candidate = response.candidates[0]

        if not candidate.content or not candidate.content.parts:
            raise GeminiServiceError(
                "Gemini response contains no content parts. "
                "The model may not have generated an image."
            )

        for part in candidate.content.parts:
            if hasattr(part, "inline_data") and part.inline_data:
                image_data = part.inline_data.data
                if isinstance(image_data, str):
                    return base64.b64decode(image_data)
                return image_data

        raise GeminiServiceError(
            "Gemini response did not contain an image. "
            "The model may have returned only text."
        )
