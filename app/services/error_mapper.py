"""Error mapper for AWS Bedrock responses.

Maps Bedrock-specific errors to user-friendly ErrorResponse objects
with actionable reasons and suggestions.
"""

from botocore.exceptions import (
    ClientError,
    ReadTimeoutError,
    ConnectTimeoutError,
    EndpointConnectionError,
)

from app.models.errors import ErrorDetail, ErrorResponse


def map_bedrock_error(error: Exception) -> ErrorResponse:
    """Map Bedrock errors to user-friendly ErrorResponse.

    Every response has a non-empty reason and at least one suggestion.
    """
    if _is_timeout_error(error):
        return _map_timeout_error(error)

    if _is_content_filter_error(error):
        return _map_content_filter_error(error)

    if _is_throttling_error(error):
        return _map_throttling_error(error)

    if _is_validation_error(error):
        return _map_validation_error(error)

    if _is_service_error(error):
        return _map_service_error(error)

    # Fallback for unknown errors
    return _map_unknown_error(error)


def _is_timeout_error(error: Exception) -> bool:
    """Check if the error is a timeout-related error."""
    if isinstance(error, (ReadTimeoutError, ConnectTimeoutError)):
        return True
    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get("Code", "")
        if error_code in ("RequestTimeout", "RequestTimeoutException"):
            return True
    return False


def _is_content_filter_error(error: Exception) -> bool:
    """Check if the error is a content filter violation."""
    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get("Code", "")
        error_message = error.response.get("Error", {}).get("Message", "").lower()
        if error_code == "ModelStreamErrorException" and "content filter" in error_message:
            return True
        if "content filter" in error_message or "content moderation" in error_message:
            return True
    # Check string representation for generic exceptions
    error_str = str(error).lower()
    if "content filter" in error_str or "content moderation" in error_str:
        return True
    return False


def _is_throttling_error(error: Exception) -> bool:
    """Check if the error is a throttling/rate limit error."""
    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get("Code", "")
        if error_code in (
            "ThrottlingException",
            "TooManyRequestsException",
            "ServiceQuotaExceededException",
        ):
            return True
    return False


def _is_validation_error(error: Exception) -> bool:
    """Check if the error is an input validation error."""
    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get("Code", "")
        if error_code in (
            "ValidationException",
            "InvalidParameterException",
            "InvalidRequestException",
        ):
            return True
    return False


def _is_service_error(error: Exception) -> bool:
    """Check if the error is a Bedrock service-level error."""
    if isinstance(error, (EndpointConnectionError,)):
        return True
    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get("Code", "")
        if error_code in (
            "InternalServerError",
            "InternalServerException",
            "ServiceUnavailableException",
            "ServiceException",
            "ModelNotReadyException",
        ):
            return True
    return False


def _map_timeout_error(error: Exception) -> ErrorResponse:
    """Map timeout errors to a user-friendly response."""
    return ErrorResponse(
        code="GENERATION_TIMEOUT",
        message="The image generation request timed out.",
        details=ErrorDetail(
            reason="The AI model took too long to generate your jewelry designs. This can happen with complex prompts or during high demand periods.",
            suggestion="Please try again. If the issue persists, try simplifying your description or using a smaller reference image.",
        ),
    )


def _map_content_filter_error(error: Exception) -> ErrorResponse:
    """Map content filter errors to a user-friendly response."""
    return ErrorResponse(
        code="CONTENT_FILTERED",
        message="Your request was flagged by the content filter.",
        details=ErrorDetail(
            reason="The AI model's content filter determined that the input or the generated output did not meet content guidelines.",
            suggestion="Please refine your text description to focus on jewelry design elements such as style, material, shape, and setting. Avoid descriptions that may be unrelated to jewelry design.",
        ),
    )


def _map_throttling_error(error: Exception) -> ErrorResponse:
    """Map throttling errors to a user-friendly response."""
    return ErrorResponse(
        code="SERVICE_THROTTLED",
        message="The service is currently experiencing high demand.",
        details=ErrorDetail(
            reason="Too many requests have been made in a short period. The AI generation service has temporarily limited requests.",
            suggestion="Please wait a moment and try again. The service will be available shortly.",
        ),
    )


def _map_validation_error(error: Exception) -> ErrorResponse:
    """Map input validation errors to a user-friendly response."""
    # Extract specific message from ClientError if available
    detail_message = ""
    if isinstance(error, ClientError):
        detail_message = error.response.get("Error", {}).get("Message", "")

    reason = "The input provided could not be processed by the AI model."
    if "image" in detail_message.lower() or "too large" in detail_message.lower():
        reason = "The uploaded image could not be processed. It may be corrupted, in an unsupported format, or too large for the model."
        suggestion = "Please re-upload your image in JPEG, PNG, or WebP format, ensuring it is under 10 MB and at least 500x500 pixels."
    else:
        reason = f"The request parameters were invalid. {detail_message}".strip()
        suggestion = "Please check your input and re-upload your image or adjust your text description, then try again."

    return ErrorResponse(
        code="INVALID_INPUT",
        message="The input could not be processed.",
        details=ErrorDetail(
            reason=reason,
            suggestion=suggestion,
        ),
    )


def _map_service_error(error: Exception) -> ErrorResponse:
    """Map Bedrock service errors to a user-friendly response."""
    return ErrorResponse(
        code="SERVICE_ERROR",
        message="The AI generation service is temporarily unavailable.",
        details=ErrorDetail(
            reason="The AI image generation service encountered an internal error or is temporarily unavailable.",
            suggestion="Please try again in a few moments. If the problem persists, the service may be undergoing maintenance.",
        ),
    )


def _map_unknown_error(error: Exception) -> ErrorResponse:
    """Map unknown/unexpected errors to a user-friendly response."""
    return ErrorResponse(
        code="GENERATION_ERROR",
        message="An unexpected error occurred during image generation.",
        details=ErrorDetail(
            reason="An unexpected error occurred while processing your request.",
            suggestion="Please try again. If the issue persists, try with a different image or description.",
        ),
    )
