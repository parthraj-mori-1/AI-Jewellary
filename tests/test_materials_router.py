"""Unit tests for the material customization router."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.middleware.auth import get_current_user
from app.models.enums import MaterialType
from app.models.material import MaterialChangeResponse
from app.routers.materials import router
from app.services.material_customizer import MaterialCustomizationError


@pytest.fixture
def app():
    """Create a test FastAPI app with the materials router and auth override."""
    test_app = FastAPI()
    test_app.include_router(router, prefix="/api/v1")

    # Override auth dependency
    async def override_get_current_user():
        return "test-user-123"

    test_app.dependency_overrides[get_current_user] = override_get_current_user
    yield test_app
    test_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    """Create a test client."""
    return TestClient(app)


@pytest.fixture
def mock_session_manager():
    """Mock the session manager."""
    with patch("app.routers.materials.SessionManager") as mock_cls:
        mock_instance = MagicMock()
        mock_instance.get_active_session_id = AsyncMock(
            return_value="session-abc"
        )
        mock_cls.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_material_service():
    """Mock the MaterialCustomizerService."""
    with patch(
        "app.routers.materials._get_material_customizer_service"
    ) as mock_factory:
        mock_service = MagicMock()
        mock_factory.return_value = mock_service
        yield mock_service


class TestApplyMaterial:
    """Tests for POST /api/v1/designs/{id}/material endpoint."""

    def test_apply_material_success(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test successful material application returns MaterialChangeResponse."""
        expected_response = MaterialChangeResponse(
            original_image_id="design-001",
            new_image_id="new-img-001",
            new_image_url="https://s3.example.com/new-image.png",
            material_applied=MaterialType.ROSE_GOLD,
            version_history=["design-001", "new-img-001"],
        )

        mock_material_service.apply_material = AsyncMock(
            return_value=expected_response
        )

        response = client.post(
            "/api/v1/designs/design-001/material",
            json={
                "design_image_id": "design-001",
                "target_material": "rose_gold",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["original_image_id"] == "design-001"
        assert data["new_image_id"] == "new-img-001"
        assert data["material_applied"] == "rose_gold"
        assert data["version_history"] == ["design-001", "new-img-001"]

    def test_apply_material_no_session(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test 404 when no active session exists."""
        mock_session_manager.get_active_session_id = AsyncMock(
            return_value=None
        )

        response = client.post(
            "/api/v1/designs/design-001/material",
            json={
                "design_image_id": "design-001",
                "target_material": "silver",
            },
        )

        assert response.status_code == 404
        assert "No active session" in response.json()["detail"]

    def test_apply_material_customization_error_returns_400_with_alternatives(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test 400 with alternatives when MaterialCustomizationError is raised."""
        alternatives = [MaterialType.SILVER, MaterialType.PLATINUM]
        mock_material_service.apply_material = AsyncMock(
            side_effect=MaterialCustomizationError(
                message="Failed to apply yellow gold to the design.",
                alternatives=alternatives,
            )
        )

        response = client.post(
            "/api/v1/designs/design-001/material",
            json={
                "design_image_id": "design-001",
                "target_material": "yellow_gold",
            },
        )

        assert response.status_code == 400
        data = response.json()["detail"]
        assert data["error"]["code"] == "MATERIAL_CUSTOMIZATION_ERROR"
        assert "alternatives" in data["error"]
        assert len(data["error"]["alternatives"]) >= 2
        assert "silver" in data["error"]["alternatives"]
        assert "platinum" in data["error"]["alternatives"]

    def test_apply_material_timeout_returns_408(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test 408 when material generation exceeds the 15s timeout."""
        mock_material_service.apply_material = AsyncMock(
            side_effect=asyncio.TimeoutError()
        )

        response = client.post(
            "/api/v1/designs/design-001/material",
            json={
                "design_image_id": "design-001",
                "target_material": "platinum",
            },
        )

        assert response.status_code == 408
        assert "timed out" in response.json()["detail"]

    def test_apply_material_design_not_found(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test 404 when the design image is not found in session."""
        mock_material_service.apply_material = AsyncMock(
            side_effect=ValueError(
                "Design image 'nonexistent' not found in session."
            )
        )

        response = client.post(
            "/api/v1/designs/nonexistent/material",
            json={
                "design_image_id": "nonexistent",
                "target_material": "silver",
            },
        )

        assert response.status_code == 404


class TestGetMaterialHistory:
    """Tests for GET /api/v1/designs/{id}/history endpoint."""

    def test_get_history_success(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test successful retrieval of version history."""
        mock_material_service._get_version_history = AsyncMock(
            return_value=["original-001", "material-002", "material-003"]
        )

        response = client.get("/api/v1/designs/material-003/history")

        assert response.status_code == 200
        data = response.json()
        assert data == ["original-001", "material-002", "material-003"]

    def test_get_history_no_session(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test 404 when no active session exists."""
        mock_session_manager.get_active_session_id = AsyncMock(
            return_value=None
        )

        response = client.get("/api/v1/designs/design-001/history")

        assert response.status_code == 404
        assert "No active session" in response.json()["detail"]

    def test_get_history_empty(
        self, client, mock_session_manager, mock_material_service
    ):
        """Test empty history for a design with no material changes."""
        mock_material_service._get_version_history = AsyncMock(
            return_value=[]
        )

        response = client.get("/api/v1/designs/design-001/history")

        assert response.status_code == 200
        assert response.json() == []
