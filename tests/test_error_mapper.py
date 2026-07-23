"""Unit tests for Bedrock error mapper."""

import pytest
from botocore.exceptions import (
    ClientError,
    ReadTimeoutError,
    ConnectTimeoutError,
    EndpointConnectionError,
)

from app.services.error_mapper import map_bedrock_error
from app.models.errors import ErrorResponse


def _make_client_error(code: str, message: str = "An error occurred") -> ClientError:
    """Helper to create a ClientError with specified code and message."""
    return ClientError(
        error_response={"Error": {"Code": code, "Message": message}},
        operation_name="InvokeModel",
    )


class TestTimeoutErrors:
    """Tests for timeout error mapping."""

    def test_read_timeout_error(self):
        error = ReadTimeoutError(endpoint_url="https://bedrock.amazonaws.com")
        result = map_bedrock_error(error)

        assert isinstance(result, ErrorResponse)
        assert result.code == "GENERATION_TIMEOUT"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0
        assert "try again" in result.details.suggestion.lower()

    def test_connect_timeout_error(self):
        error = ConnectTimeoutError(endpoint_url="https://bedrock.amazonaws.com")
        result = map_bedrock_error(error)

        assert result.code == "GENERATION_TIMEOUT"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0

    def test_request_timeout_client_error(self):
        error = _make_client_error("RequestTimeout")
        result = map_bedrock_error(error)

        assert result.code == "GENERATION_TIMEOUT"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0


class TestContentFilterErrors:
    """Tests for content filter error mapping."""

    def test_model_stream_content_filter(self):
        error = _make_client_error(
            "ModelStreamErrorException",
            "Output blocked by content filter",
        )
        result = map_bedrock_error(error)

        assert result.code == "CONTENT_FILTERED"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0
        assert "refine" in result.details.suggestion.lower()

    def test_generic_content_filter_message(self):
        error = _make_client_error(
            "AccessDeniedException",
            "Request blocked by content moderation policy",
        )
        result = map_bedrock_error(error)

        assert result.code == "CONTENT_FILTERED"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0


class TestThrottlingErrors:
    """Tests for throttling error mapping."""

    def test_throttling_exception(self):
        error = _make_client_error("ThrottlingException")
        result = map_bedrock_error(error)

        assert result.code == "SERVICE_THROTTLED"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0
        assert "wait" in result.details.suggestion.lower()

    def test_too_many_requests(self):
        error = _make_client_error("TooManyRequestsException")
        result = map_bedrock_error(error)

        assert result.code == "SERVICE_THROTTLED"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0


class TestValidationErrors:
    """Tests for validation/invalid input error mapping."""

    def test_validation_exception(self):
        error = _make_client_error(
            "ValidationException",
            "Invalid parameter: image too large",
        )
        result = map_bedrock_error(error)

        assert result.code == "INVALID_INPUT"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0
        assert "re-upload" in result.details.suggestion.lower()

    def test_invalid_parameter_exception(self):
        error = _make_client_error(
            "InvalidParameterException",
            "The provided parameters are not valid",
        )
        result = map_bedrock_error(error)

        assert result.code == "INVALID_INPUT"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0

    def test_invalid_request_exception(self):
        error = _make_client_error("InvalidRequestException", "Bad request format")
        result = map_bedrock_error(error)

        assert result.code == "INVALID_INPUT"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0


class TestServiceErrors:
    """Tests for service-level error mapping."""

    def test_internal_server_error(self):
        error = _make_client_error("InternalServerError")
        result = map_bedrock_error(error)

        assert result.code == "SERVICE_ERROR"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0
        assert "try again" in result.details.suggestion.lower()

    def test_service_unavailable(self):
        error = _make_client_error("ServiceUnavailableException")
        result = map_bedrock_error(error)

        assert result.code == "SERVICE_ERROR"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0

    def test_endpoint_connection_error(self):
        error = EndpointConnectionError(endpoint_url="https://bedrock.amazonaws.com")
        result = map_bedrock_error(error)

        assert result.code == "SERVICE_ERROR"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0


class TestUnknownErrors:
    """Tests for unknown/fallback error mapping."""

    def test_generic_exception(self):
        error = RuntimeError("Something unexpected happened")
        result = map_bedrock_error(error)

        assert isinstance(result, ErrorResponse)
        assert result.code == "GENERATION_ERROR"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0

    def test_value_error(self):
        error = ValueError("Invalid value")
        result = map_bedrock_error(error)

        assert result.code == "GENERATION_ERROR"
        assert result.details is not None
        assert len(result.details.reason) > 0
        assert len(result.details.suggestion) > 0


class TestErrorResponseInvariants:
    """Tests that every error response meets the required invariants."""

    @pytest.mark.parametrize(
        "error",
        [
            ReadTimeoutError(endpoint_url="https://bedrock.amazonaws.com"),
            ConnectTimeoutError(endpoint_url="https://bedrock.amazonaws.com"),
            _make_client_error("ModelStreamErrorException", "content filter triggered"),
            _make_client_error("ThrottlingException"),
            _make_client_error("ValidationException", "image too large"),
            _make_client_error("InternalServerError"),
            _make_client_error("ServiceUnavailableException"),
            EndpointConnectionError(endpoint_url="https://bedrock.amazonaws.com"),
            RuntimeError("Unknown error"),
            Exception("Generic failure"),
        ],
        ids=[
            "read_timeout",
            "connect_timeout",
            "content_filter",
            "throttling",
            "validation",
            "internal_server",
            "service_unavailable",
            "endpoint_connection",
            "runtime_error",
            "generic_exception",
        ],
    )
    def test_every_response_has_non_empty_reason_and_suggestion(self, error):
        """Every error response must have non-empty reason and at least one suggestion."""
        result = map_bedrock_error(error)

        assert isinstance(result, ErrorResponse)
        assert result.details is not None
        assert result.details.reason is not None
        assert len(result.details.reason.strip()) > 0, "reason must be non-empty"
        assert result.details.suggestion is not None
        assert len(result.details.suggestion.strip()) > 0, "suggestion must be non-empty"

    @pytest.mark.parametrize(
        "error",
        [
            ReadTimeoutError(endpoint_url="https://bedrock.amazonaws.com"),
            _make_client_error("ModelStreamErrorException", "content filter triggered"),
            _make_client_error("ValidationException", "bad input"),
            _make_client_error("InternalServerError"),
            RuntimeError("Unknown"),
        ],
        ids=[
            "timeout",
            "content_filter",
            "validation",
            "service_error",
            "unknown",
        ],
    )
    def test_every_response_has_non_empty_code_and_message(self, error):
        """Every error response must have a non-empty code and message."""
        result = map_bedrock_error(error)

        assert len(result.code.strip()) > 0
        assert len(result.message.strip()) > 0
