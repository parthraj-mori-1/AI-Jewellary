"""Unit tests for the session router endpoints."""

import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.middleware.auth import get_current_user
from app.models.session import Session, SessionItem


@pytest.fixture
def future_ttl():
    """TTL value 24 hours in the future."""
    return int(time.time()) + 86400


@pytest.fixture
def mock_session(future_ttl):
    """Create a mock Session object."""
    return Session(
        user_id="user-123",
        items=[
            SessionItem(
                item_id="item-001",
                item_type="design",
                image_url="https://s3.example.com/img.png",
                metadata={"prompt": "gold ring"},
                created_at=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
                is_selected=False,
                parent_id=None,
            )
        ],
        created_at=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
        ttl=future_ttl,
        branches={},
    )


@pytest.fixture(autouse=True)
def override_auth():
    """Override the auth dependency to return a test user."""

    async def mock_get_current_user():
        return "user-123"

    app.dependency_overrides[get_current_user] = mock_get_current_user
    yield
    app.dependency_overrides.clear()


class TestGetSession:
    """Tests for GET /api/v1/session endpoint."""

    @pytest.mark.asyncio
    async def test_get_session_returns_existing_session(self, mock_session):
        """GET /session returns existing active session."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "session-abc"
            manager.get_session.return_value = mock_session
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/api/v1/session")

            assert response.status_code == 200
            data = response.json()
            assert data["session_id"] == "session-abc"
            assert data["user_id"] == "user-123"
            assert len(data["items"]) == 1
            assert data["items"][0]["item_id"] == "item-001"

    @pytest.mark.asyncio
    async def test_get_session_creates_new_when_none_exists(self, mock_session):
        """GET /session creates a new session when no active session exists."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = None
            manager.create_session.return_value = "new-session-id"
            manager.get_session.return_value = mock_session
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/api/v1/session")

            assert response.status_code == 200
            manager.create_session.assert_called_once_with("user-123")

    @pytest.mark.asyncio
    async def test_get_session_recreates_on_expired(self, mock_session):
        """GET /session creates new session if existing one has expired."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "expired-session"
            manager.get_session.side_effect = [
                HTTPException(status_code=410, detail="Session expired"),
                mock_session,
            ]
            manager.create_session.return_value = "fresh-session"
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/api/v1/session")

            assert response.status_code == 200
            manager.create_session.assert_called_once_with("user-123")


class TestSelectItem:
    """Tests for POST /api/v1/session/select/{item_id} endpoint."""

    @pytest.mark.asyncio
    async def test_select_item_success(self):
        """POST /session/select/{item_id} marks item as selected."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "session-abc"
            manager.select_item.return_value = None
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/select/item-001"
                )

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "selected"
            assert data["item_id"] == "item-001"
            manager.select_item.assert_called_once_with(
                "user-123", "session-abc", "item-001"
            )

    @pytest.mark.asyncio
    async def test_select_item_no_session_returns_410(self):
        """POST /session/select/{item_id} returns 410 when no active session."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = None
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/select/item-001"
                )

            assert response.status_code == 410

    @pytest.mark.asyncio
    async def test_select_item_not_found_returns_404(self):
        """POST /session/select/{item_id} returns 404 when item not found."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "session-abc"
            manager.select_item.side_effect = HTTPException(
                status_code=404, detail="Item not found"
            )
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/select/missing-item"
                )

            assert response.status_code == 404


class TestCreateBranch:
    """Tests for POST /api/v1/session/branch/{item_id} endpoint."""

    @pytest.mark.asyncio
    async def test_create_branch_success(self):
        """POST /session/branch/{item_id} creates a branch."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "session-abc"
            manager.create_branch.return_value = "branch-item-xyz"
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/branch/parent-001"
                )

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "branched"
            assert data["branch_item_id"] == "branch-item-xyz"
            assert data["parent_id"] == "parent-001"
            manager.create_branch.assert_called_once_with(
                "user-123", "session-abc", "parent-001"
            )

    @pytest.mark.asyncio
    async def test_create_branch_no_session_returns_410(self):
        """POST /session/branch/{item_id} returns 410 when no active session."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = None
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/branch/parent-001"
                )

            assert response.status_code == 410

    @pytest.mark.asyncio
    async def test_create_branch_parent_not_found_returns_404(self):
        """POST /session/branch/{item_id} returns 404 when parent not found."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "session-abc"
            manager.create_branch.side_effect = HTTPException(
                status_code=404, detail="Parent not found"
            )
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/branch/missing-parent"
                )

            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_create_branch_limit_reached_returns_409(self):
        """POST /session/branch/{item_id} returns 409 when branch limit reached."""
        with patch(
            "app.routers.session._get_session_manager"
        ) as mock_get_manager:
            manager = AsyncMock()
            manager.get_active_session_id.return_value = "session-abc"
            manager.create_branch.side_effect = HTTPException(
                status_code=409, detail="Branching limit reached"
            )
            mock_get_manager.return_value = manager

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/api/v1/session/branch/parent-001"
                )

            assert response.status_code == 409
