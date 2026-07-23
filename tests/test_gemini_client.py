"""Unit tests for the Gemini client wrapper."""

import base64
from unittest.mock import MagicMock, patch

import pytest

from app.services.gemini_client import (
    GeminiImageClient,
    GeminiServiceError,
    GeminiTimeoutError,
)


@pytest.fixture
def mock_settings():
    """Mock settings for Gemini client."""
    with patch("app.services.gemini_client.get_settings") as mock_get:
        settings = MagicMock()
        settings.gemini_api_key = "test-api-key"
        settings.gemini_model = "gemini-2.0-flash-preview-image-generation"
        settings.gemini_timeout = 20
        mock_get.return_value = settings
        yield settings


@pytest.fixture
def mock_genai():
    """Mock the google.generativeai module."""
    with patch("app.services.gemini_client.genai") as mock:
        yield mock


@pytest.fixture
def client(mock_settings, mock_genai):
    """Create a GeminiImageClient with mocked dependencies."""
    return GeminiImageClient()


class TestGeminiImageClientInit:
    """Tests for GeminiImageClient initialization."""

    def test_configures_api_key(self, mock_settings, mock_genai):
        """Should configure genai with the API key from settings."""
        GeminiImageClient()
        mock_genai.configure.assert_called_once_with(api_key="test-api-key")

    def test_creates_model_with_correct_name(self, mock_settings, mock_genai):
        """Should create a GenerativeModel with the configured model name."""
        GeminiImageClient()
        mock_genai.GenerativeModel.assert_called_once_with(
            model_name="gemini-2.0-flash-preview-image-generation",
            generation_config={"response_modalities": ["TEXT", "IMAGE"]},
        )


class TestGenerateTryon:
    """Tests for the generate_tryon method."""

    def test_successful_generation_returns_image_bytes(self, client, mock_genai):
        """Should return composite image bytes on successful generation."""
        expected_image = b"composite-image-data"

        # Set up mock response
        mock_part = MagicMock()
        mock_part.inline_data = MagicMock()
        mock_part.inline_data.data = expected_image

        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_genai.GenerativeModel.return_value.generate_content.return_value = (
            mock_response
        )

        result = client.generate_tryon(
            jewelry_image=b"jewelry-bytes",
            user_photo=b"photo-bytes",
            instruction="Place this necklace on the person's neck",
        )

        assert result == expected_image

    def test_sends_multimodal_content(self, client, mock_genai):
        """Should send text instruction and both images as content parts."""
        mock_part = MagicMock()
        mock_part.inline_data = MagicMock()
        mock_part.inline_data.data = b"result"

        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        jewelry_bytes = b"jewelry-image"
        photo_bytes = b"user-photo"
        instruction = "Place this ring on the person's finger"

        client.generate_tryon(jewelry_bytes, photo_bytes, instruction)

        # Verify generate_content was called with correct content
        call_args = mock_model.generate_content.call_args
        contents = call_args[0][0]

        # First part is the text instruction
        assert contents[0] == instruction

        # Second part is the jewelry image
        assert contents[1]["mime_type"] == "image/png"
        assert contents[1]["data"] == base64.b64encode(jewelry_bytes).decode("utf-8")

        # Third part is the user photo
        assert contents[2]["mime_type"] == "image/jpeg"
        assert contents[2]["data"] == base64.b64encode(photo_bytes).decode("utf-8")

    def test_passes_timeout_in_request_options(self, client, mock_genai):
        """Should pass the configured timeout in request_options."""
        mock_part = MagicMock()
        mock_part.inline_data = MagicMock()
        mock_part.inline_data.data = b"result"

        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        client.generate_tryon(b"j", b"p", "instruction")

        call_kwargs = mock_model.generate_content.call_args[1]
        assert call_kwargs["request_options"] == {"timeout": 20}

    def test_timeout_raises_gemini_timeout_error(self, client, mock_genai):
        """Should raise GeminiTimeoutError with retry suggestion on timeout."""
        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.side_effect = Exception(
            "Deadline exceeded: timeout waiting for response"
        )

        with pytest.raises(GeminiTimeoutError) as exc_info:
            client.generate_tryon(b"j", b"p", "instruction")

        assert "timed out" in str(exc_info.value)
        assert "retry" in str(exc_info.value).lower()

    def test_deadline_error_raises_timeout(self, client, mock_genai):
        """Should treat 'deadline' errors as timeout errors."""
        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.side_effect = Exception(
            "Request deadline exceeded"
        )

        with pytest.raises(GeminiTimeoutError):
            client.generate_tryon(b"j", b"p", "instruction")

    def test_generic_error_raises_service_error(self, client, mock_genai):
        """Should raise GeminiServiceError for non-timeout errors."""
        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.side_effect = Exception("Internal server error")

        with pytest.raises(GeminiServiceError) as exc_info:
            client.generate_tryon(b"j", b"p", "instruction")

        assert "Internal server error" in str(exc_info.value)

    def test_no_candidates_raises_service_error(self, client, mock_genai):
        """Should raise GeminiServiceError when no candidates are returned."""
        mock_response = MagicMock()
        mock_response.candidates = []

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        with pytest.raises(GeminiServiceError) as exc_info:
            client.generate_tryon(b"j", b"p", "instruction")

        assert "no candidates" in str(exc_info.value)

    def test_no_content_parts_raises_service_error(self, client, mock_genai):
        """Should raise GeminiServiceError when content has no parts."""
        mock_candidate = MagicMock()
        mock_candidate.content.parts = []

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        with pytest.raises(GeminiServiceError) as exc_info:
            client.generate_tryon(b"j", b"p", "instruction")

        assert "no content parts" in str(exc_info.value)

    def test_no_image_in_response_raises_service_error(self, client, mock_genai):
        """Should raise GeminiServiceError when response has text only, no image."""
        mock_part = MagicMock()
        mock_part.inline_data = None

        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        with pytest.raises(GeminiServiceError) as exc_info:
            client.generate_tryon(b"j", b"p", "instruction")

        assert "did not contain an image" in str(exc_info.value)

    def test_base64_string_response_decoded(self, client, mock_genai):
        """Should decode base64 string response to bytes."""
        raw_image = b"hello-image-data"
        b64_encoded = base64.b64encode(raw_image).decode("utf-8")

        mock_part = MagicMock()
        mock_part.inline_data = MagicMock()
        mock_part.inline_data.data = b64_encoded

        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        result = client.generate_tryon(b"j", b"p", "instruction")
        assert result == raw_image

    def test_bytes_response_returned_directly(self, client, mock_genai):
        """Should return bytes response directly without decoding."""
        raw_image = b"direct-bytes-image"

        mock_part = MagicMock()
        mock_part.inline_data = MagicMock()
        mock_part.inline_data.data = raw_image

        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]

        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]

        mock_model = mock_genai.GenerativeModel.return_value
        mock_model.generate_content.return_value = mock_response

        result = client.generate_tryon(b"j", b"p", "instruction")
        assert result == raw_image
