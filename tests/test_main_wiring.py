"""Tests for app/main.py wiring: routers, CORS, and global error handlers."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock

from app.main import app


@pytest.fixture
def client():
    """Create a test client for the FastAPI app."""
    return TestClient(app, raise_server_exceptions=False)


class TestRouterRegistration:
    """Verify all expected routers are registered."""

    def test_all_routers_registered(self, client):
        """All 8 routers plus health check should have their routes registered."""
        # Collect all route paths including from included routers
        routes = set()
        for route in app.routes:
            if hasattr(route, "path"):
                routes.add(route.path)
            # _IncludedRouter in newer Starlette uses effective_candidates()
            if hasattr(route, "effective_candidates") and callable(route.effective_candidates):
                for candidate in route.effective_candidates():
                    if hasattr(candidate, "path"):
                        routes.add(candidate.path)

        # Auth routes
        assert "/api/v1/auth/login" in routes
        assert "/api/v1/auth/logout" in routes

        # Session routes
        assert "/api/v1/session" in routes
        assert "/api/v1/session/select/{item_id}" in routes
        assert "/api/v1/session/branch/{item_id}" in routes

        # Design routes
        assert "/api/v1/designs/generate" in routes

        # Material routes (under /designs prefix)
        assert "/api/v1/designs/{design_id}/material" in routes
        assert "/api/v1/designs/{design_id}/history" in routes

        # Resource routes
        assert "/api/v1/resources/identify" in routes
        assert "/api/v1/resources/{id}/manual" in routes

        # Accessory routes
        assert "/api/v1/accessories/match" in routes
        assert "/api/v1/accessories/samples" in routes

        # Try-on routes
        assert "/api/v1/tryon/generate" in routes

        # Cost routes
        assert "/api/v1/cost/estimate/{design_id}" in routes
        assert "/api/v1/cost/adjust" in routes
        assert "/api/v1/cost/currency/{currency}" in routes

        # Health check
        assert "/health" in routes


class TestHealthEndpoint:
    """Test the health check endpoint."""

    def test_health_check_returns_200(self, client):
        """Health check should return 200 with status healthy."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "AI Jewelry Design Assistant"


class TestCORSConfiguration:
    """Test CORS middleware is properly configured."""

    def test_cors_allows_frontend_origin(self, client):
        """CORS should allow requests from the frontend origin."""
        response = client.options(
            "/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"

    def test_cors_allows_credentials(self, client):
        """CORS should allow credentials."""
        response = client.options(
            "/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert response.headers.get("access-control-allow-credentials") == "true"


class TestGlobalExceptionHandler:
    """Test the global exception handler returns consistent error format."""

    def test_unhandled_exception_returns_500(self, client):
        """Unhandled exceptions should return 500 with consistent error format."""
        # Trigger an unhandled exception via a route that raises one
        # We'll hit the session endpoint which will fail because DynamoDB isn't configured
        # but the auth middleware will reject first. Let's use a custom approach.

        # Add a temporary route that raises an unhandled exception
        from fastapi import APIRouter

        test_router = APIRouter()

        @test_router.get("/_test_error")
        async def trigger_error():
            raise RuntimeError("Simulated unhandled error")

        app.include_router(test_router)

        response = client.get("/_test_error")
        assert response.status_code == 500
        data = response.json()
        assert "error" in data
        assert data["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert data["error"]["message"] == "An unexpected error occurred. Please try again later."
        assert data["error"]["details"] is None

    def test_validation_error_returns_422(self, client):
        """Validation errors should return 422 with consistent error format."""
        # POST to login without a body triggers validation error
        response = client.post("/api/v1/auth/login")
        assert response.status_code == 422
        data = response.json()
        assert "error" in data
        assert data["error"]["code"] == "VALIDATION_ERROR"
        assert "details" in data["error"]
        assert "errors" in data["error"]["details"]

    def test_error_format_does_not_leak_internals(self, client):
        """Error responses should not expose stack traces or internal details."""
        from fastapi import APIRouter

        test_router = APIRouter()

        @test_router.get("/_test_internal_error")
        async def trigger_internal():
            raise ValueError("Internal secret: db_password=abc123")

        app.include_router(test_router)

        response = client.get("/_test_internal_error")
        assert response.status_code == 500
        data = response.json()
        # Should not contain the internal error message
        assert "db_password" not in str(data)
        assert "abc123" not in str(data)
        assert data["error"]["message"] == "An unexpected error occurred. Please try again later."


class TestAuthMiddlewareOnProtectedRoutes:
    """Verify protected routes require authentication."""

    def test_session_endpoint_requires_auth(self, client):
        """Session endpoint should return 422 without Authorization header."""
        response = client.get("/api/v1/session")
        # FastAPI returns 422 when a required header is missing
        assert response.status_code == 422

    def test_session_endpoint_rejects_invalid_token(self, client):
        """Session endpoint should return 401 or 503 with invalid Bearer token.

        401 if token validation fails, 503 if Cognito is unreachable (both indicate
        the auth middleware is active and protecting the route).
        """
        response = client.get(
            "/api/v1/session",
            headers={"Authorization": "Bearer invalid-token"},
        )
        # Either 401 (invalid token) or 503 (Cognito unreachable) confirms auth is active
        assert response.status_code in (401, 503)

    def test_designs_endpoint_requires_auth(self, client):
        """Designs endpoint should return 422 without Authorization header."""
        response = client.post("/api/v1/designs/generate")
        assert response.status_code == 422

    def test_tryon_endpoint_requires_auth(self, client):
        """Try-on endpoint should return 422 without Authorization header."""
        response = client.post("/api/v1/tryon/generate")
        assert response.status_code == 422

    def test_cost_endpoint_requires_auth(self, client):
        """Cost endpoint should return 422 without Authorization header."""
        response = client.get("/api/v1/cost/estimate/some-id")
        assert response.status_code == 422
