"""Unit tests for the auth router (login/logout endpoints)."""

from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

# Test constants
TEST_REGION = "us-east-1"
TEST_CLIENT_ID = "test-client-id-123"
TEST_ACCESS_TOKEN = "test-access-token-abc"
TEST_ID_TOKEN = "test-id-token-xyz"
TEST_REFRESH_TOKEN = "test-refresh-token-456"


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    with patch("app.routers.auth.get_settings") as mock:
        settings = mock.return_value
        settings.cognito_region = TEST_REGION
        settings.aws_region = TEST_REGION
        settings.cognito_app_client_id = TEST_CLIENT_ID
        yield settings


@pytest.fixture
def mock_cognito_client():
    """Mock boto3 Cognito client."""
    with patch("app.routers.auth.boto3.client") as mock_boto:
        mock_client = MagicMock()
        mock_boto.return_value = mock_client
        yield mock_client


class TestLoginEndpoint:
    """Tests for POST /api/v1/auth/login."""

    def test_successful_login_returns_tokens(self, mock_settings, mock_cognito_client):
        """Valid credentials return id_token, access_token, and refresh_token."""
        mock_cognito_client.initiate_auth.return_value = {
            "AuthenticationResult": {
                "IdToken": TEST_ID_TOKEN,
                "AccessToken": TEST_ACCESS_TOKEN,
                "RefreshToken": TEST_REFRESH_TOKEN,
            }
        }

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "testuser", "password": "testpass123"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id_token"] == TEST_ID_TOKEN
        assert data["access_token"] == TEST_ACCESS_TOKEN
        assert data["refresh_token"] == TEST_REFRESH_TOKEN

    def test_successful_login_without_refresh_token(
        self, mock_settings, mock_cognito_client
    ):
        """Login succeeds even when refresh_token is not returned."""
        mock_cognito_client.initiate_auth.return_value = {
            "AuthenticationResult": {
                "IdToken": TEST_ID_TOKEN,
                "AccessToken": TEST_ACCESS_TOKEN,
            }
        }

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "testuser", "password": "testpass123"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id_token"] == TEST_ID_TOKEN
        assert data["access_token"] == TEST_ACCESS_TOKEN
        assert data["refresh_token"] is None

    def test_invalid_credentials_returns_401(
        self, mock_settings, mock_cognito_client
    ):
        """Invalid username/password returns 401 with generic message."""
        mock_cognito_client.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Incorrect username or password."}},
            "InitiateAuth",
        )

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "wronguser", "password": "wrongpass"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid credentials"

    def test_user_not_found_returns_401(self, mock_settings, mock_cognito_client):
        """Non-existent user returns 401 with generic message (no field-specific info)."""
        mock_cognito_client.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "UserNotFoundException", "Message": "User does not exist."}},
            "InitiateAuth",
        )

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "nonexistent", "password": "somepass"},
        )

        assert response.status_code == 401
        detail = response.json()["detail"]
        assert detail == "Invalid credentials"
        # Verify no credential-specific info is leaked
        assert "username" not in detail.lower()
        assert "password" not in detail.lower()
        assert "user" not in detail.lower()

    def test_user_not_confirmed_returns_401(
        self, mock_settings, mock_cognito_client
    ):
        """Unconfirmed user returns 401 with generic message."""
        mock_cognito_client.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "UserNotConfirmedException", "Message": "User is not confirmed."}},
            "InitiateAuth",
        )

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "unconfirmed", "password": "somepass"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid credentials"

    def test_cognito_unreachable_returns_503(
        self, mock_settings, mock_cognito_client
    ):
        """Cognito service unreachable returns 503."""
        mock_cognito_client.initiate_auth.side_effect = BotoCoreError()

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "testuser", "password": "testpass"},
        )

        assert response.status_code == 503
        assert "temporarily unavailable" in response.json()["detail"]

    def test_cognito_service_error_returns_503(
        self, mock_settings, mock_cognito_client
    ):
        """Cognito internal service error returns 503."""
        mock_cognito_client.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "InternalErrorException", "Message": "Internal error"}},
            "InitiateAuth",
        )

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "testuser", "password": "testpass"},
        )

        assert response.status_code == 503
        assert "temporarily unavailable" in response.json()["detail"]

    def test_login_uses_user_password_auth_flow(
        self, mock_settings, mock_cognito_client
    ):
        """Login uses USER_PASSWORD_AUTH flow with correct parameters."""
        mock_cognito_client.initiate_auth.return_value = {
            "AuthenticationResult": {
                "IdToken": TEST_ID_TOKEN,
                "AccessToken": TEST_ACCESS_TOKEN,
                "RefreshToken": TEST_REFRESH_TOKEN,
            }
        }

        client.post(
            "/api/v1/auth/login",
            json={"username": "testuser", "password": "testpass123"},
        )

        mock_cognito_client.initiate_auth.assert_called_once_with(
            ClientId=TEST_CLIENT_ID,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={
                "USERNAME": "testuser",
                "PASSWORD": "testpass123",
            },
        )

    def test_login_missing_username_returns_422(self, mock_settings):
        """Request without username returns validation error."""
        response = client.post(
            "/api/v1/auth/login",
            json={"password": "testpass123"},
        )

        assert response.status_code == 422

    def test_login_missing_password_returns_422(self, mock_settings):
        """Request without password returns validation error."""
        response = client.post(
            "/api/v1/auth/login",
            json={"username": "testuser"},
        )

        assert response.status_code == 422

    def test_no_auth_result_returns_401(self, mock_settings, mock_cognito_client):
        """Empty AuthenticationResult returns 401."""
        mock_cognito_client.initiate_auth.return_value = {}

        response = client.post(
            "/api/v1/auth/login",
            json={"username": "testuser", "password": "testpass123"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid credentials"


class TestLogoutEndpoint:
    """Tests for POST /api/v1/auth/logout."""

    def test_successful_logout(self, mock_settings, mock_cognito_client):
        """Valid token results in successful logout."""
        mock_cognito_client.global_sign_out.return_value = {}

        response = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {TEST_ACCESS_TOKEN}"},
        )

        assert response.status_code == 200
        assert response.json()["message"] == "Successfully logged out"

    def test_logout_calls_global_sign_out(self, mock_settings, mock_cognito_client):
        """Logout calls GlobalSignOut with the access token."""
        mock_cognito_client.global_sign_out.return_value = {}

        client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {TEST_ACCESS_TOKEN}"},
        )

        mock_cognito_client.global_sign_out.assert_called_once_with(
            AccessToken=TEST_ACCESS_TOKEN,
        )

    def test_logout_invalid_token_returns_401(
        self, mock_settings, mock_cognito_client
    ):
        """Invalid/expired token for logout returns 401."""
        mock_cognito_client.global_sign_out.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Access Token has expired"}},
            "GlobalSignOut",
        )

        response = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": "Bearer expired-token"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid credentials"

    def test_logout_missing_bearer_prefix_returns_401(self, mock_settings):
        """Token without Bearer prefix returns 401."""
        response = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": "InvalidScheme some-token"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid credentials"

    def test_logout_empty_token_returns_401(self, mock_settings):
        """Empty token after Bearer returns 401."""
        response = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": "Bearer "},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid credentials"

    def test_logout_missing_authorization_header_returns_422(self, mock_settings):
        """Missing Authorization header returns 422."""
        response = client.post("/api/v1/auth/logout")

        assert response.status_code == 422

    def test_logout_cognito_unreachable_returns_503(
        self, mock_settings, mock_cognito_client
    ):
        """Cognito unreachable during logout returns 503."""
        mock_cognito_client.global_sign_out.side_effect = BotoCoreError()

        response = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {TEST_ACCESS_TOKEN}"},
        )

        assert response.status_code == 503
        assert "temporarily unavailable" in response.json()["detail"]
