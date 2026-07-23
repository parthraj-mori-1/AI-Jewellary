"""Unit tests for the Cognito JWT auth middleware."""

import json
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from jose import jwt

from app.middleware.auth import clear_jwks_cache, get_current_user

# Test constants
TEST_REGION = "us-east-1"
TEST_USER_POOL_ID = "us-east-1_TestPool"
TEST_CLIENT_ID = "test-client-id-123"
TEST_ISSUER = f"https://cognito-idp.{TEST_REGION}.amazonaws.com/{TEST_USER_POOL_ID}"
TEST_USER_SUB = "abc123-def456-ghi789"


# RSA key pair for testing (generated for tests only)
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend
import base64
import struct


def _generate_test_rsa_key():
    """Generate an RSA key pair for testing."""
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
        backend=default_backend(),
    )
    return private_key


def _get_jwks_from_key(private_key, kid="test-key-id"):
    """Convert an RSA private key to JWKS format."""
    public_key = private_key.public_key()
    public_numbers = public_key.public_numbers()

    # Encode n and e as base64url
    def _int_to_base64url(value, length=None):
        value_bytes = value.to_bytes(
            (value.bit_length() + 7) // 8, byteorder="big"
        )
        return base64.urlsafe_b64encode(value_bytes).rstrip(b"=").decode("ascii")

    n = _int_to_base64url(public_numbers.n)
    e = _int_to_base64url(public_numbers.e)

    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": kid,
                "use": "sig",
                "alg": "RS256",
                "n": n,
                "e": e,
            }
        ]
    }


def _create_test_token(private_key, kid="test-key-id", claims=None):
    """Create a signed JWT for testing."""
    now = datetime.now(timezone.utc)
    default_claims = {
        "sub": TEST_USER_SUB,
        "iss": TEST_ISSUER,
        "aud": TEST_CLIENT_ID,
        "exp": int((now + timedelta(hours=1)).timestamp()),
        "iat": int(now.timestamp()),
        "token_use": "id",
    }
    if claims:
        default_claims.update(claims)

    # Get the private key in PEM format
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    token = jwt.encode(
        default_claims,
        pem,
        algorithm="RS256",
        headers={"kid": kid},
    )
    return token


@pytest.fixture(autouse=True)
def clear_cache():
    """Clear JWKS cache before each test."""
    clear_jwks_cache()
    yield
    clear_jwks_cache()


@pytest.fixture
def test_key():
    """Generate a test RSA key pair."""
    return _generate_test_rsa_key()


@pytest.fixture
def test_jwks(test_key):
    """Generate test JWKS from the test key."""
    return _get_jwks_from_key(test_key)


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    with patch("app.middleware.auth.get_settings") as mock:
        settings = mock.return_value
        settings.cognito_region = TEST_REGION
        settings.aws_region = TEST_REGION
        settings.cognito_user_pool_id = TEST_USER_POOL_ID
        settings.cognito_app_client_id = TEST_CLIENT_ID
        yield settings


@pytest.fixture
def mock_jwks_fetch(test_jwks):
    """Mock the JWKS fetch to return test keys."""
    with patch("app.middleware.auth._fetch_jwks", new_callable=AsyncMock) as mock:
        mock.return_value = test_jwks
        yield mock


class TestGetCurrentUser:
    """Tests for the get_current_user dependency."""

    @pytest.mark.asyncio
    async def test_valid_token_returns_user_id(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Valid JWT returns the sub claim as user_id."""
        token = _create_test_token(test_key)
        authorization = f"Bearer {token}"

        user_id = await get_current_user(authorization=authorization)

        assert user_id == TEST_USER_SUB

    @pytest.mark.asyncio
    async def test_missing_bearer_prefix_returns_401(self, mock_settings, mock_jwks_fetch):
        """Token without Bearer prefix raises 401."""
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization="InvalidScheme some-token")

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_empty_token_returns_401(self, mock_settings, mock_jwks_fetch):
        """Empty token after Bearer raises 401."""
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization="Bearer ")

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_malformed_token_returns_401(self, mock_settings, mock_jwks_fetch):
        """Malformed JWT raises 401."""
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization="Bearer not.a.valid.jwt")

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_expired_token_returns_401(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Expired JWT raises 401."""
        from fastapi import HTTPException

        expired_claims = {
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
        }
        token = _create_test_token(test_key, claims=expired_claims)
        authorization = f"Bearer {token}"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization=authorization)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_wrong_audience_returns_401(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Token with wrong audience raises 401."""
        from fastapi import HTTPException

        wrong_aud_claims = {"aud": "wrong-client-id"}
        token = _create_test_token(test_key, claims=wrong_aud_claims)
        authorization = f"Bearer {token}"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization=authorization)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_wrong_issuer_returns_401(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Token with wrong issuer raises 401."""
        from fastapi import HTTPException

        wrong_iss_claims = {"iss": "https://wrong-issuer.example.com"}
        token = _create_test_token(test_key, claims=wrong_iss_claims)
        authorization = f"Bearer {token}"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization=authorization)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_no_sub_claim_returns_401(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Token missing sub claim raises 401."""
        from fastapi import HTTPException

        # Create token without sub
        now = datetime.now(timezone.utc)
        claims = {
            "sub": "",
            "iss": TEST_ISSUER,
            "aud": TEST_CLIENT_ID,
            "exp": int((now + timedelta(hours=1)).timestamp()),
            "iat": int(now.timestamp()),
        }
        token = _create_test_token(test_key, claims=claims)
        authorization = f"Bearer {token}"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization=authorization)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_wrong_kid_returns_401(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Token signed with unknown kid raises 401."""
        from fastapi import HTTPException

        token = _create_test_token(test_key, kid="unknown-key-id")
        authorization = f"Bearer {token}"

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization=authorization)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_generic_error_no_credential_info(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """Error messages never specify which credential part failed."""
        from fastapi import HTTPException

        # Test various failure modes and confirm all use the same generic message
        test_cases = [
            "Bearer invalid-token",
            "Basic some-token",
            "Bearer ",
        ]

        for auth_header in test_cases:
            with pytest.raises(HTTPException) as exc_info:
                await get_current_user(authorization=auth_header)

            # Verify the error message is generic
            assert exc_info.value.detail == "Invalid credentials"
            # Verify no field-specific info
            assert "password" not in exc_info.value.detail.lower()
            assert "username" not in exc_info.value.detail.lower()
            assert "token" not in exc_info.value.detail.lower()
            assert "expired" not in exc_info.value.detail.lower()

    @pytest.mark.asyncio
    async def test_cognito_unreachable_returns_503(self, mock_settings):
        """503 is returned when Cognito JWKS endpoint is unreachable."""
        from fastapi import HTTPException

        with patch("app.middleware.auth._fetch_jwks", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.side_effect = HTTPException(
                status_code=503,
                detail="Authentication service temporarily unavailable",
            )

            with pytest.raises(HTTPException) as exc_info:
                await get_current_user(authorization="Bearer some-token")

            assert exc_info.value.status_code == 503
            assert "temporarily unavailable" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_sub_extraction_for_session_association(
        self, test_key, mock_settings, mock_jwks_fetch
    ):
        """The sub claim is correctly extracted and can be used as session key."""
        custom_sub = "user-12345-abcde-67890"
        token = _create_test_token(test_key, claims={"sub": custom_sub})
        authorization = f"Bearer {token}"

        user_id = await get_current_user(authorization=authorization)

        assert user_id == custom_sub
        # Verify it can form a valid DynamoDB partition key
        partition_key = f"USER#{user_id}"
        assert partition_key == f"USER#{custom_sub}"


class TestJWKSCaching:
    """Tests for JWKS caching behavior."""

    @pytest.mark.asyncio
    async def test_jwks_is_cached(self, test_key, test_jwks, mock_settings):
        """JWKS keys are cached after first fetch."""
        from app.middleware.auth import _fetch_jwks, _jwks_cache

        with patch("app.middleware.auth.httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.json.return_value = test_jwks
            mock_response.raise_for_status = MagicMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_class.return_value = mock_client

            # First fetch should hit the network
            result1 = await _fetch_jwks(TEST_REGION, TEST_USER_POOL_ID)
            assert result1 == test_jwks

            # Second fetch should use cache (no additional network call)
            result2 = await _fetch_jwks(TEST_REGION, TEST_USER_POOL_ID)
            assert result2 == test_jwks

            # Only one network call should have been made
            assert mock_client.get.call_count == 1

    @pytest.mark.asyncio
    async def test_fetch_jwks_network_error_raises_503(self, mock_settings):
        """Network errors when fetching JWKS raise 503."""
        from fastapi import HTTPException
        from app.middleware.auth import _fetch_jwks

        with patch("app.middleware.auth.httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(
                side_effect=httpx.TimeoutException("Connection timeout")
            )
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_class.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await _fetch_jwks(TEST_REGION, TEST_USER_POOL_ID)

            assert exc_info.value.status_code == 503
            assert "temporarily unavailable" in exc_info.value.detail
