"""Tests for the Bedrock client wrapper."""

import base64
import json
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

from app.services.bedrock_client import (
    BedrockContentFilterError,
    BedrockImageClient,
    BedrockServiceError,
    BedrockTimeoutError,
)


def _make_base64_image() -> str:
    """Create a valid base64-encoded string for testing."""
    return base64.b64encode(b"fake-image-data").decode("utf-8")


def _make_bedrock_response(num_images: int = 4) -> dict:
    """Create a mock Bedrock response with the given number of images."""
    return {"images": [_make_base64_image() for _ in range(num_images)]}


@pytest.fixture
def mock_settings():
    """Patch settings for testing."""
    with patch("app.services.bedrock_client.get_settings") as mock:
        settings = MagicMock()
        settings.bedrock_model_id = "amazon.titan-image-generator-v2:0"
        settings.bedrock_region = "us-east-1"
        settings.bedrock_max_retries = 3
        settings.bedrock_backoff_base = 2
        settings.bedrock_timeout = 30
        settings.aws_access_key_id = "test-key"
        settings.aws_secret_access_key = "test-secret"
        mock.return_value = settings
        yield settings


@pytest.fixture
def mock_boto3_session(mock_settings):
    """Patch boto3.Session for testing."""
    with patch("app.services.bedrock_client.boto3.Session") as mock_session_cls:
        mock_session = MagicMock()
        mock_client = MagicMock()
        mock_session.client.return_value = mock_client
        mock_session_cls.return_value = mock_session
        yield mock_client


@pytest.fixture
def client(mock_boto3_session):
    """Create a BedrockImageClient with mocked dependencies."""
    return BedrockImageClient()


class TestBuildRequest:
    """Tests for request construction."""

    def test_text_image_request(self, client):
        """TEXT_IMAGE request includes textToImageParams with text."""
        body = client._build_request(
            "TEXT_IMAGE", {"text": "a gold ring"}, None
        )
        assert body["taskType"] == "TEXT_IMAGE"
        assert body["textToImageParams"] == {"text": "a gold ring"}
        assert "imageVariationParams" not in body
        assert body["imageGenerationConfig"]["numberOfImages"] == 4
        assert body["imageGenerationConfig"]["height"] == 512
        assert body["imageGenerationConfig"]["width"] == 512
        assert body["imageGenerationConfig"]["cfgScale"] == 8.0

    def test_image_variation_request(self, client):
        """IMAGE_VARIATION request includes imageVariationParams."""
        img_b64 = _make_base64_image()
        body = client._build_request(
            "IMAGE_VARIATION",
            {"images": [img_b64], "text": "make it silver"},
            None,
        )
        assert body["taskType"] == "IMAGE_VARIATION"
        assert body["imageVariationParams"] == {
            "images": [img_b64],
            "text": "make it silver",
        }
        assert "textToImageParams" not in body

    def test_custom_config_overrides_defaults(self, client):
        """Custom config overrides default generation config."""
        body = client._build_request(
            "TEXT_IMAGE",
            {"text": "a diamond necklace"},
            {"numberOfImages": 2, "height": 1024, "width": 1024},
        )
        assert body["imageGenerationConfig"]["numberOfImages"] == 2
        assert body["imageGenerationConfig"]["height"] == 1024
        assert body["imageGenerationConfig"]["width"] == 1024
        # cfgScale should remain default since not overridden
        assert body["imageGenerationConfig"]["cfgScale"] == 8.0

    def test_default_config_when_none(self, client):
        """Uses default config when no overrides provided."""
        body = client._build_request("TEXT_IMAGE", {"text": "test"}, None)
        assert body["imageGenerationConfig"] == {
            "numberOfImages": 4,
            "height": 512,
            "width": 512,
            "cfgScale": 8.0,
        }


class TestInvokeTitanImage:
    """Tests for the main invoke_titan_image method."""

    def test_successful_text_image_invocation(self, client, mock_boto3_session):
        """Successful TEXT_IMAGE invocation returns list of base64 images."""
        response_body = _make_bedrock_response(4)
        mock_response = MagicMock()
        mock_response.__getitem__ = lambda self, key: (
            MagicMock(read=MagicMock(return_value=json.dumps(response_body).encode()))
            if key == "body"
            else None
        )
        mock_boto3_session.invoke_model.return_value = {"body": MagicMock(read=MagicMock(return_value=json.dumps(response_body).encode()))}

        images = client.invoke_titan_image("TEXT_IMAGE", {"text": "a gold ring"})

        assert len(images) == 4
        for img in images:
            # Verify each is valid base64
            base64.b64decode(img, validate=True)

    def test_successful_image_variation_invocation(self, client, mock_boto3_session):
        """Successful IMAGE_VARIATION invocation returns list of base64 images."""
        response_body = _make_bedrock_response(4)
        mock_boto3_session.invoke_model.return_value = {
            "body": MagicMock(read=MagicMock(return_value=json.dumps(response_body).encode()))
        }

        img_b64 = _make_base64_image()
        images = client.invoke_titan_image(
            "IMAGE_VARIATION",
            {"images": [img_b64], "text": "make it platinum"},
        )

        assert len(images) == 4

    def test_unsupported_task_type_raises_value_error(self, client):
        """Unsupported task type raises ValueError."""
        with pytest.raises(ValueError, match="Unsupported task type"):
            client.invoke_titan_image("INPAINTING", {"text": "test"})

    def test_timeout_raises_bedrock_timeout_error(self, client, mock_boto3_session):
        """ReadTimeoutError after retries raises BedrockTimeoutError."""
        mock_boto3_session.invoke_model.side_effect = ReadTimeoutError(endpoint_url="https://bedrock.us-east-1.amazonaws.com")

        with patch.object(client, "_wait_backoff"):
            with pytest.raises(BedrockTimeoutError, match="timed out after 3 attempts"):
                client.invoke_titan_image("TEXT_IMAGE", {"text": "a ring"})

        # Should have been called max_retries times
        assert mock_boto3_session.invoke_model.call_count == 3

    def test_content_filter_raises_immediately(self, client, mock_boto3_session):
        """Content filter error raises immediately without retry."""
        error_response = {
            "Error": {
                "Code": "ValidationException",
                "Message": "Input image/text content is not allowed",
            }
        }
        mock_boto3_session.invoke_model.side_effect = ClientError(
            error_response, "InvokeModel"
        )

        with pytest.raises(BedrockContentFilterError, match="Content filtered"):
            client.invoke_titan_image("TEXT_IMAGE", {"text": "inappropriate content"})

        # Should not retry on content filter
        assert mock_boto3_session.invoke_model.call_count == 1

    def test_service_error_retries_then_raises(self, client, mock_boto3_session):
        """Service error retries then raises BedrockServiceError."""
        error_response = {
            "Error": {
                "Code": "ThrottlingException",
                "Message": "Rate exceeded",
            }
        }
        mock_boto3_session.invoke_model.side_effect = ClientError(
            error_response, "InvokeModel"
        )

        with patch.object(client, "_wait_backoff"):
            with pytest.raises(BedrockServiceError, match="after 3 attempts"):
                client.invoke_titan_image("TEXT_IMAGE", {"text": "a ring"})

        assert mock_boto3_session.invoke_model.call_count == 3

    def test_retry_succeeds_on_second_attempt(self, client, mock_boto3_session):
        """Retry succeeds when second attempt works."""
        response_body = _make_bedrock_response(4)
        mock_boto3_session.invoke_model.side_effect = [
            ReadTimeoutError(endpoint_url="https://bedrock.us-east-1.amazonaws.com"),
            {"body": MagicMock(read=MagicMock(return_value=json.dumps(response_body).encode()))},
        ]

        with patch.object(client, "_wait_backoff"):
            images = client.invoke_titan_image("TEXT_IMAGE", {"text": "a ring"})

        assert len(images) == 4
        assert mock_boto3_session.invoke_model.call_count == 2


class TestParseResponse:
    """Tests for response parsing."""

    def test_valid_response_extracts_images(self, client):
        """Valid response body returns list of base64 strings."""
        response_body = _make_bedrock_response(4)
        images = client._parse_response(response_body)
        assert len(images) == 4

    def test_missing_images_field_raises_error(self, client):
        """Missing 'images' field raises BedrockServiceError."""
        with pytest.raises(BedrockServiceError, match="missing or invalid"):
            client._parse_response({})

    def test_empty_images_list_raises_error(self, client):
        """Empty images list raises BedrockServiceError."""
        with pytest.raises(BedrockServiceError, match="missing or invalid"):
            client._parse_response({"images": []})

    def test_invalid_base64_raises_error(self, client):
        """Invalid base64 in images raises BedrockServiceError."""
        with pytest.raises(BedrockServiceError, match="not valid base64"):
            client._parse_response({"images": ["not-valid-base64!!!"]})

    def test_non_string_image_raises_error(self, client):
        """Non-string image entry raises BedrockServiceError."""
        with pytest.raises(BedrockServiceError, match="not a string"):
            client._parse_response({"images": [123, 456]})


class TestExponentialBackoff:
    """Tests for retry backoff behavior."""

    def test_backoff_wait_times(self, client):
        """Backoff follows exponential pattern: base^(attempt+1)."""
        with patch("app.services.bedrock_client.time.sleep") as mock_sleep:
            client._wait_backoff(0)  # 2^1 = 2s
            mock_sleep.assert_called_with(2)

            client._wait_backoff(1)  # 2^2 = 4s
            mock_sleep.assert_called_with(4)

            client._wait_backoff(2)  # 2^3 = 8s
            mock_sleep.assert_called_with(8)
