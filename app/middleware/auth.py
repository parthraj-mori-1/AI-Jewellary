"""Cognito JWT authentication middleware.

Validates JWT tokens from AWS Cognito and extracts user identity
for session association.
"""

import time
from typing import Optional

import httpx
from fastapi import Header, HTTPException
from jose import JWTError, jwk, jwt
from jose.utils import base64url_decode

from app.config.settings import get_settings

# In-memory JWKS cache
_jwks_cache: Optional[dict] = None
_jwks_cache_timestamp: float = 0.0
_JWKS_CACHE_TTL_SECONDS: int = 3600  # 1 hour


async def _fetch_jwks(region: str, user_pool_id: str) -> dict:
    """Fetch JWKS from Cognito well-known endpoint.

    Raises HTTPException(503) if Cognito is unreachable.
    """
    global _jwks_cache, _jwks_cache_timestamp

    # Return cached keys if still fresh
    if _jwks_cache and (time.time() - _jwks_cache_timestamp) < _JWKS_CACHE_TTL_SECONDS:
        return _jwks_cache

    jwks_url = (
        f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"
        f"/.well-known/jwks.json"
    )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(jwks_url)
            response.raise_for_status()
            jwks_data = response.json()
    except (httpx.HTTPError, httpx.TimeoutException):
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable",
        )

    _jwks_cache = jwks_data
    _jwks_cache_timestamp = time.time()
    return jwks_data


def _get_signing_key(token: str, jwks: dict) -> Optional[dict]:
    """Find the signing key in JWKS that matches the token's kid header."""
    try:
        unverified_header = jwt.get_unverified_header(token)
    except JWTError:
        return None

    kid = unverified_header.get("kid")
    if not kid:
        return None

    for key in jwks.get("keys", []):
        if key.get("kid") == kid:
            return key

    return None


async def get_current_user(authorization: str = Header(...)) -> str:
    """Validate Cognito JWT and return user_id (sub claim).

    This is a FastAPI dependency that extracts and validates the Bearer token
    from the Authorization header.

    Returns:
        str: The Cognito user ID (sub claim) for session association.

    Raises:
        HTTPException(401): If token is invalid, expired, or malformed.
        HTTPException(503): If Cognito JWKS endpoint is unreachable.
    """
    settings = get_settings()
    region = settings.cognito_region or settings.aws_region
    user_pool_id = settings.cognito_user_pool_id
    client_id = settings.cognito_app_client_id

    # Extract token from Bearer scheme
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    token = authorization[len("Bearer "):]

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    # Fetch JWKS (cached)
    jwks = await _fetch_jwks(region, user_pool_id)

    # Find the matching signing key
    signing_key = _get_signing_key(token, jwks)
    if not signing_key:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    # Construct the public key
    try:
        public_key = jwk.construct(signing_key)
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    # Verify and decode the token
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"

    try:
        payload = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=issuer,
            options={
                "verify_exp": True,
                "verify_aud": True,
                "verify_iss": True,
            },
        )
    except JWTError:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    # Extract sub claim
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
        )

    return user_id


def clear_jwks_cache() -> None:
    """Clear the JWKS cache. Useful for testing."""
    global _jwks_cache, _jwks_cache_timestamp
    _jwks_cache = None
    _jwks_cache_timestamp = 0.0
