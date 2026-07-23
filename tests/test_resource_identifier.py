"""Unit tests for the ResourceIdentifierService."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.models.enums import ResourceType
from app.models.resource import IdentifiedResource, ResourceIdentificationResponse
from app.services.resource_identifier import (
    CONFIDENCE_THRESHOLD,
    ResourceIdentificationError,
    ResourceIdentificationTimeoutError,
    ResourceIdentifierService,
)


@pytest.fixture
def mock_settings():
    """Create mock settings for testing."""
    with patch("app.services.resource_identifier.get_settings") as mock:
        settings = MagicMock()
        settings.bedrock_region = "us-east-1"
        settings.aws_access_key_id = "test-key"
        settings.aws_secret_access_key = "test-secret"
        mock.return_value = settings
        yield settings


@pytest.fixture
def mock_boto3_session():
    """Mock boto3 Session and bedrock-runtime client."""
    with patch("app.services.resource_identifier.boto3.Session") as mock_session_cls:
        mock_session = MagicMock()
        mock_client = MagicMock()
        mock_session.client.return_value = mock_client
        mock_session_cls.return_value = mock_session
        yield mock_client


@pytest.fixture
def service(mock_settings, mock_boto3_session):
    """Create a ResourceIdentifierService with mocked dependencies."""
    svc = ResourceIdentifierService()
    return svc


@pytest.fixture
def sample_image_bytes():
    """Sample image bytes for testing."""
    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def _make_bedrock_response(resources: list[dict]) -> MagicMock:
    """Create a mock Bedrock response with the given resources JSON."""
    response_text = json.dumps({"resources": resources})
    response_body = {
        "content": [{"type": "text", "text": response_text}]
    }
    mock_response = MagicMock()
    mock_response.__getitem__ = lambda self, key: {
        "body": MagicMock(read=MagicMock(return_value=json.dumps(response_body).encode()))
    }[key]
    return mock_response


class TestResourceIdentifierService:
    """Tests for ResourceIdentifierService."""

    def test_identify_resources_metal(self, service, mock_boto3_session, sample_image_bytes):
        """Test identification of a metal resource."""
        resources_data = [
            {
                "name": "Yellow Gold",
                "type": "metal",
                "confidence": 0.92,
                "estimated_weight_grams": [5.0, 8.0],
                "estimated_carat": None,
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-123",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        assert isinstance(result, ResourceIdentificationResponse)
        assert result.design_image_id == "img-123"
        assert len(result.resources) == 1

        resource = result.resources[0]
        assert resource.name == "Yellow Gold"
        assert resource.type == ResourceType.METAL
        assert resource.confidence == 0.92
        assert resource.estimated_weight_grams == (5.0, 8.0)
        assert resource.estimated_carat is None
        assert resource.is_unidentified is False

    def test_identify_resources_gemstone(self, service, mock_boto3_session, sample_image_bytes):
        """Test identification of a gemstone resource."""
        resources_data = [
            {
                "name": "Ruby",
                "type": "gemstone",
                "confidence": 0.85,
                "estimated_weight_grams": None,
                "estimated_carat": [0.5, 1.2],
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-456",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        assert len(result.resources) == 1
        resource = result.resources[0]
        assert resource.name == "Ruby"
        assert resource.type == ResourceType.GEMSTONE
        assert resource.confidence == 0.85
        assert resource.estimated_weight_grams is None
        assert resource.estimated_carat == (0.5, 1.2)
        assert resource.is_unidentified is False

    def test_identify_resources_diamond(self, service, mock_boto3_session, sample_image_bytes):
        """Test identification of a diamond resource."""
        resources_data = [
            {
                "name": "Diamond",
                "type": "diamond",
                "confidence": 0.78,
                "estimated_weight_grams": None,
                "estimated_carat": [1.0, 2.5],
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-789",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        resource = result.resources[0]
        assert resource.name == "Diamond"
        assert resource.type == ResourceType.DIAMOND
        assert resource.estimated_carat == (1.0, 2.5)
        assert resource.is_unidentified is False

    def test_low_confidence_marks_unidentified(self, service, mock_boto3_session, sample_image_bytes):
        """Test that resources with confidence < 0.7 are marked unidentified."""
        resources_data = [
            {
                "name": "Unknown Metal",
                "type": "metal",
                "confidence": 0.55,
                "estimated_weight_grams": [2.0, 4.0],
                "estimated_carat": None,
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-low",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        resource = result.resources[0]
        assert resource.confidence == 0.55
        assert resource.is_unidentified is True

    def test_confidence_exactly_at_threshold(self, service, mock_boto3_session, sample_image_bytes):
        """Test resource with confidence exactly at 0.7 is NOT unidentified."""
        resources_data = [
            {
                "name": "Silver",
                "type": "metal",
                "confidence": 0.7,
                "estimated_weight_grams": [3.0, 5.0],
                "estimated_carat": None,
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-threshold",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        resource = result.resources[0]
        assert resource.confidence == 0.7
        assert resource.is_unidentified is False

    def test_multiple_resources(self, service, mock_boto3_session, sample_image_bytes):
        """Test identification of multiple resources in one image."""
        resources_data = [
            {
                "name": "Yellow Gold",
                "type": "metal",
                "confidence": 0.95,
                "estimated_weight_grams": [10.0, 15.0],
                "estimated_carat": None,
            },
            {
                "name": "Ruby",
                "type": "gemstone",
                "confidence": 0.82,
                "estimated_weight_grams": None,
                "estimated_carat": [0.3, 0.8],
            },
            {
                "name": "Diamond",
                "type": "diamond",
                "confidence": 0.60,
                "estimated_weight_grams": None,
                "estimated_carat": [0.1, 0.3],
            },
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-multi",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        assert len(result.resources) == 3
        assert result.resources[0].is_unidentified is False
        assert result.resources[1].is_unidentified is False
        assert result.resources[2].is_unidentified is True  # confidence 0.60 < 0.7

    def test_weight_range_min_max_ordering(self, service, mock_boto3_session, sample_image_bytes):
        """Test that weight range is always (min, max) even if model returns reversed."""
        resources_data = [
            {
                "name": "Silver",
                "type": "metal",
                "confidence": 0.9,
                "estimated_weight_grams": [8.0, 3.0],  # Reversed!
                "estimated_carat": None,
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-reversed",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        resource = result.resources[0]
        assert resource.estimated_weight_grams == (3.0, 8.0)

    def test_timeout_raises_timeout_error(self, service, mock_boto3_session, sample_image_bytes):
        """Test that ReadTimeoutError raises ResourceIdentificationTimeoutError."""
        from botocore.exceptions import ReadTimeoutError

        mock_boto3_session.invoke_model.side_effect = ReadTimeoutError(endpoint_url="test")

        with pytest.raises(ResourceIdentificationTimeoutError) as exc_info:
            service.identify_resources(
                design_image_id="img-timeout",
                image_bytes=sample_image_bytes,
                user_id="user-1",
                session_id="sess-1",
            )

        assert "timed out" in str(exc_info.value)
        assert "retry" in str(exc_info.value).lower() or "manually" in str(exc_info.value).lower()

    def test_invalid_json_response_raises_error(self, service, mock_boto3_session, sample_image_bytes):
        """Test that invalid JSON in model response raises an error."""
        body_json = json.dumps({"content": [{"type": "text", "text": "not valid json at all"}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        with pytest.raises(ResourceIdentificationError) as exc_info:
            service.identify_resources(
                design_image_id="img-invalid",
                image_bytes=sample_image_bytes,
                user_id="user-1",
                session_id="sess-1",
            )

        assert "parse" in str(exc_info.value).lower() or "JSON" in str(exc_info.value)

    def test_json_embedded_in_text(self, service, mock_boto3_session, sample_image_bytes):
        """Test that JSON embedded in surrounding text is correctly extracted."""
        json_data = json.dumps({
            "resources": [
                {
                    "name": "Platinum",
                    "type": "metal",
                    "confidence": 0.88,
                    "estimated_weight_grams": [4.0, 6.0],
                    "estimated_carat": None,
                }
            ]
        })
        text_with_json = f"Here is my analysis:\n{json_data}\n\nHope this helps!"
        body_json = json.dumps({"content": [{"type": "text", "text": text_with_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-embedded",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        assert len(result.resources) == 1
        assert result.resources[0].name == "Platinum"

    def test_skips_invalid_resource_entries(self, service, mock_boto3_session, sample_image_bytes):
        """Test that invalid resource entries are skipped gracefully."""
        resources_data = [
            {
                "name": "Yellow Gold",
                "type": "metal",
                "confidence": 0.9,
                "estimated_weight_grams": [5.0, 8.0],
                "estimated_carat": None,
            },
            {
                # Missing 'name' field - should be skipped
                "type": "gemstone",
                "confidence": 0.8,
            },
            {
                "name": "Diamond",
                "type": "diamond",
                "confidence": 0.75,
                "estimated_weight_grams": None,
                "estimated_carat": [0.5, 1.0],
            },
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        result = service.identify_resources(
            design_image_id="img-skip",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        # Should have 2 valid resources (skipped the invalid one)
        assert len(result.resources) == 2
        assert result.resources[0].name == "Yellow Gold"
        assert result.resources[1].name == "Diamond"

    def test_analysis_timestamp_is_set(self, service, mock_boto3_session, sample_image_bytes):
        """Test that analysis_timestamp is set to current UTC time."""
        resources_data = [
            {
                "name": "Silver",
                "type": "metal",
                "confidence": 0.9,
                "estimated_weight_grams": [2.0, 3.0],
                "estimated_carat": None,
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        before = datetime.now(timezone.utc)
        result = service.identify_resources(
            design_image_id="img-time",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )
        after = datetime.now(timezone.utc)

        assert before <= result.analysis_timestamp <= after

    def test_invokes_correct_model_id(self, service, mock_boto3_session, sample_image_bytes):
        """Test that the service calls the correct Claude 3 Haiku model."""
        resources_data = [
            {
                "name": "Gold",
                "type": "metal",
                "confidence": 0.9,
                "estimated_weight_grams": [5.0, 8.0],
                "estimated_carat": None,
            }
        ]
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        service.identify_resources(
            design_image_id="img-model",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        call_kwargs = mock_boto3_session.invoke_model.call_args[1]
        assert call_kwargs["modelId"] == "anthropic.claude-3-haiku-20240307-v1:0"

    def test_sends_image_as_base64(self, service, mock_boto3_session, sample_image_bytes):
        """Test that the image is sent as base64 in the request."""
        import base64

        resources_data = []
        response_json = json.dumps({"resources": resources_data})
        body_json = json.dumps({"content": [{"type": "text", "text": response_json}]})

        mock_body = MagicMock()
        mock_body.read.return_value = body_json.encode()
        mock_boto3_session.invoke_model.return_value = {"body": mock_body}

        service.identify_resources(
            design_image_id="img-b64",
            image_bytes=sample_image_bytes,
            user_id="user-1",
            session_id="sess-1",
        )

        call_kwargs = mock_boto3_session.invoke_model.call_args[1]
        request_body = json.loads(call_kwargs["body"])

        # Verify the image is in the request as base64
        messages = request_body["messages"]
        assert len(messages) == 1
        content = messages[0]["content"]
        image_block = content[0]
        assert image_block["type"] == "image"
        assert image_block["source"]["type"] == "base64"
        expected_b64 = base64.b64encode(sample_image_bytes).decode("utf-8")
        assert image_block["source"]["data"] == expected_b64
