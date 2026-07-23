"""Authentication router for login and logout via AWS Cognito."""

from typing import Optional

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.config.settings import get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    """Login request payload."""

    username: str
    password: str


class LoginResponse(BaseModel):
    """Login response with JWT tokens."""

    id_token: str
    access_token: str
    refresh_token: Optional[str] = None


class LogoutResponse(BaseModel):
    """Logout response message."""

    message: str


def _get_cognito_client():
    """Create a boto3 Cognito Identity Provider client."""
    settings = get_settings()
    region = settings.cognito_region or settings.aws_region
    return boto3.client("cognito-idp", region_name=region)


@router.post("/login", response_model=LoginResponse)
async def login(request: LoginRequest) -> LoginResponse:
    """Authenticate user via Cognito and return JWT tokens.

    Uses USER_PASSWORD_AUTH flow with a public client (no client secret).
    Returns id_token, access_token, and refresh_token on success.

    Raises:
        HTTPException(401): If credentials are invalid.
        HTTPException(503): If Cognito is unreachable.
    """
    settings = get_settings()
    client_id = settings.cognito_app_client_id

    try:
        client = _get_cognito_client()
        response = client.initiate_auth(
            ClientId=client_id,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={
                "USERNAME": request.username,
                "PASSWORD": request.password,
            },
        )
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "")
        # All auth-related failures return generic 401
        if error_code in (
            "NotAuthorizedException",
            "UserNotFoundException",
            "UserNotConfirmedException",
            "PasswordResetRequiredException",
            "InvalidParameterException",
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid credentials",
            )
        # Service-level errors → 503
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable",
        )
    except (BotoCoreError, Exception):
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable",
        )

    auth_result = response.get("AuthenticationResult")
    if not auth_result:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    return LoginResponse(
        id_token=auth_result["IdToken"],
        access_token=auth_result["AccessToken"],
        refresh_token=auth_result.get("RefreshToken"),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(authorization: str = Header(...)) -> LogoutResponse:
    """Invalidate the user's session token via Cognito GlobalSignOut.

    Requires a valid Bearer token in the Authorization header.

    Raises:
        HTTPException(401): If the token is invalid or expired.
        HTTPException(503): If Cognito is unreachable.
    """
    # Extract token from Bearer scheme
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    access_token = authorization[len("Bearer "):]

    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    try:
        client = _get_cognito_client()
        client.global_sign_out(AccessToken=access_token)
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "")
        if error_code in ("NotAuthorizedException", "InvalidParameterException"):
            raise HTTPException(
                status_code=401,
                detail="Invalid credentials",
            )
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable",
        )
    except (BotoCoreError, Exception):
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable",
        )

    return LogoutResponse(message="Successfully logged out")
