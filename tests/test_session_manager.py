"""Unit tests for the DynamoDB session manager service."""

import time
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.config.settings import Settings
from app.models.session import Session, SessionItem
from app.services.session_manager import SessionManager


@pytest.fixture
def settings():
    """Create test settings."""
    return Settings(
        aws_region="us-east-1",
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
        dynamodb_sessions_table="test-sessions",
        session_ttl_seconds=86400,
        session_max_items=50,
        session_max_branches_per_parent=10,
    )


@pytest.fixture
def mock_table():
    """Create a mock DynamoDB table."""
    return MagicMock()


@pytest.fixture
def session_manager(settings, mock_table):
    """Create a SessionManager with a mocked DynamoDB table."""
    with patch("app.services.session_manager.boto3.resource") as mock_resource:
        mock_dynamodb = MagicMock()
        mock_dynamodb.Table.return_value = mock_table
        mock_resource.return_value = mock_dynamodb
        manager = SessionManager(settings)
    return manager


@pytest.fixture
def sample_session_item():
    """Create a sample SessionItem for testing."""
    return SessionItem(
        item_id="item-001",
        item_type="design",
        image_url="https://s3.example.com/img.png",
        metadata={"prompt": "gold ring"},
        created_at=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
        is_selected=False,
        parent_id=None,
    )


class TestCreateSession:
    """Tests for create_session method."""

    @pytest.mark.asyncio
    async def test_create_session_returns_uuid(self, session_manager, mock_table):
        """create_session returns a valid UUID string."""
        session_id = await session_manager.create_session("user-123")

        assert session_id is not None
        assert len(session_id) == 36  # UUID format
        assert "-" in session_id

    @pytest.mark.asyncio
    async def test_create_session_writes_metadata_item(
        self, session_manager, mock_table
    ):
        """create_session writes a metadata marker to DynamoDB."""
        session_id = await session_manager.create_session("user-abc")

        mock_table.put_item.assert_called_once()
        item = mock_table.put_item.call_args[1]["Item"]

        assert item["PK"] == "USER#user-abc"
        assert item["SK"].startswith(f"SESSION#{session_id}#ITEM#__metadata__")
        assert item["item_type"] == "session_metadata"
        assert item["GSI1PK"] == f"SESSION#{session_id}"
        assert item["GSI1SK"].startswith("CREATED#")

    @pytest.mark.asyncio
    async def test_create_session_sets_ttl_24h(self, session_manager, mock_table):
        """create_session sets TTL to created_at + 86400 seconds."""
        await session_manager.create_session("user-xyz")

        item = mock_table.put_item.call_args[1]["Item"]
        created_at = datetime.fromisoformat(item["created_at"])
        expected_ttl = int(created_at.timestamp()) + 86400

        assert item["ttl"] == expected_ttl


class TestAddItem:
    """Tests for add_item method."""

    @pytest.mark.asyncio
    async def test_add_item_success(
        self, session_manager, mock_table, sample_session_item
    ):
        """add_item writes item to DynamoDB and returns it."""
        # Mock session metadata exists and is not expired
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.return_value = {
            "Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}
        }
        # Mock item count query
        mock_table.query.return_value = {"Count": 5}

        result = await session_manager.add_item(
            "user-123", "session-001", sample_session_item
        )

        assert result == sample_session_item
        assert mock_table.put_item.called

    @pytest.mark.asyncio
    async def test_add_item_rejects_at_50_items(
        self, session_manager, mock_table, sample_session_item
    ):
        """add_item raises 409 when session has 50 items."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.return_value = {
            "Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}
        }
        # 51 items in query (including metadata marker) -> 50 real items
        mock_table.query.return_value = {"Count": 51}

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.add_item(
                "user-123", "session-001", sample_session_item
            )

        assert exc_info.value.status_code == 409
        assert "50" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_add_item_expired_session_raises_410(
        self, session_manager, mock_table, sample_session_item
    ):
        """add_item raises 410 when session TTL has passed."""
        expired_ttl = int(time.time()) - 100
        mock_table.get_item.return_value = {
            "Item": {"ttl": expired_ttl, "created_at": "2024-01-14T10:00:00+00:00"}
        }

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.add_item(
                "user-123", "session-001", sample_session_item
            )

        assert exc_info.value.status_code == 410

    @pytest.mark.asyncio
    async def test_add_item_nonexistent_session_raises_410(
        self, session_manager, mock_table, sample_session_item
    ):
        """add_item raises 410 when session metadata doesn't exist."""
        mock_table.get_item.return_value = {}

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.add_item(
                "user-123", "nonexistent-session", sample_session_item
            )

        assert exc_info.value.status_code == 410

    @pytest.mark.asyncio
    async def test_add_item_writes_correct_keys(
        self, session_manager, mock_table, sample_session_item
    ):
        """add_item writes with correct PK/SK and GSI attributes."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.return_value = {
            "Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}
        }
        mock_table.query.return_value = {"Count": 3}

        await session_manager.add_item(
            "user-123", "session-001", sample_session_item
        )

        item = mock_table.put_item.call_args[1]["Item"]
        assert item["PK"] == "USER#user-123"
        assert item["SK"] == "SESSION#session-001#ITEM#item-001"
        assert item["GSI1PK"] == "SESSION#session-001"
        assert item["GSI1SK"].startswith("CREATED#")
        assert item["item_type"] == "design"


class TestGetSession:
    """Tests for get_session method."""

    @pytest.mark.asyncio
    async def test_get_session_returns_session_object(
        self, session_manager, mock_table
    ):
        """get_session returns a Session with items parsed from DynamoDB."""
        future_ttl = int(time.time()) + 86400
        mock_table.query.return_value = {
            "Items": [
                {
                    "PK": "USER#user-123",
                    "SK": "SESSION#s1#ITEM#__metadata__",
                    "item_type": "session_metadata",
                    "created_at": "2024-01-15T10:00:00+00:00",
                    "ttl": future_ttl,
                    "image_url": "",
                    "metadata": {},
                    "is_selected": False,
                },
                {
                    "PK": "USER#user-123",
                    "SK": "SESSION#s1#ITEM#item-001",
                    "item_type": "design",
                    "image_url": "https://img.example.com/1.png",
                    "metadata": {"prompt": "ring"},
                    "is_selected": True,
                    "parent_id": None,
                    "created_at": "2024-01-15T10:01:00+00:00",
                    "ttl": future_ttl,
                },
            ]
        }

        session = await session_manager.get_session("user-123", "s1")

        assert isinstance(session, Session)
        assert session.user_id == "user-123"
        assert len(session.items) == 1
        assert session.items[0].item_id == "item-001"
        assert session.items[0].is_selected is True

    @pytest.mark.asyncio
    async def test_get_session_expired_raises_410(
        self, session_manager, mock_table
    ):
        """get_session raises 410 for expired sessions."""
        expired_ttl = int(time.time()) - 100
        mock_table.query.return_value = {
            "Items": [
                {
                    "PK": "USER#user-123",
                    "SK": "SESSION#s1#ITEM#__metadata__",
                    "item_type": "session_metadata",
                    "created_at": "2024-01-14T10:00:00+00:00",
                    "ttl": expired_ttl,
                    "image_url": "",
                    "metadata": {},
                    "is_selected": False,
                }
            ]
        }

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.get_session("user-123", "s1")

        assert exc_info.value.status_code == 410

    @pytest.mark.asyncio
    async def test_get_session_empty_raises_410(
        self, session_manager, mock_table
    ):
        """get_session raises 410 when no items are returned."""
        mock_table.query.return_value = {"Items": []}

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.get_session("user-123", "nonexistent")

        assert exc_info.value.status_code == 410

    @pytest.mark.asyncio
    async def test_get_session_builds_branches_dict(
        self, session_manager, mock_table
    ):
        """get_session correctly tracks parent-child relationships."""
        future_ttl = int(time.time()) + 86400
        mock_table.query.return_value = {
            "Items": [
                {
                    "PK": "USER#user-123",
                    "SK": "SESSION#s1#ITEM#__metadata__",
                    "item_type": "session_metadata",
                    "created_at": "2024-01-15T10:00:00+00:00",
                    "ttl": future_ttl,
                    "image_url": "",
                    "metadata": {},
                    "is_selected": False,
                },
                {
                    "PK": "USER#user-123",
                    "SK": "SESSION#s1#ITEM#parent-001",
                    "item_type": "design",
                    "image_url": "https://img.example.com/1.png",
                    "metadata": {},
                    "is_selected": False,
                    "parent_id": None,
                    "created_at": "2024-01-15T10:01:00+00:00",
                    "ttl": future_ttl,
                },
                {
                    "PK": "USER#user-123",
                    "SK": "SESSION#s1#ITEM#child-001",
                    "item_type": "branch",
                    "image_url": "https://img.example.com/2.png",
                    "metadata": {},
                    "is_selected": False,
                    "parent_id": "parent-001",
                    "created_at": "2024-01-15T10:02:00+00:00",
                    "ttl": future_ttl,
                },
            ]
        }

        session = await session_manager.get_session("user-123", "s1")

        assert "parent-001" in session.branches
        assert "child-001" in session.branches["parent-001"]


class TestSelectItem:
    """Tests for select_item method."""

    @pytest.mark.asyncio
    async def test_select_item_success(self, session_manager, mock_table):
        """select_item updates is_selected to True."""
        future_ttl = int(time.time()) + 86400
        # First call: validate session (metadata)
        # Second call: get_item to check existence
        mock_table.get_item.side_effect = [
            {"Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}},
            {"Item": {"PK": "USER#user-1", "SK": "SESSION#s1#ITEM#item-1", "is_selected": False}},
        ]

        await session_manager.select_item("user-1", "s1", "item-1")

        mock_table.update_item.assert_called_once()
        update_args = mock_table.update_item.call_args[1]
        assert update_args["UpdateExpression"] == "SET is_selected = :val"
        assert update_args["ExpressionAttributeValues"][":val"] is True

    @pytest.mark.asyncio
    async def test_select_item_not_found_raises_404(
        self, session_manager, mock_table
    ):
        """select_item raises 404 when item doesn't exist."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.side_effect = [
            {"Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}},
            {},  # Item not found
        ]

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.select_item("user-1", "s1", "missing-item")

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_select_item_expired_session_raises_410(
        self, session_manager, mock_table
    ):
        """select_item raises 410 when session has expired."""
        expired_ttl = int(time.time()) - 100
        mock_table.get_item.return_value = {
            "Item": {"ttl": expired_ttl, "created_at": "2024-01-14T10:00:00+00:00"}
        }

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.select_item("user-1", "s1", "item-1")

        assert exc_info.value.status_code == 410


class TestCreateBranch:
    """Tests for create_branch method."""

    @pytest.mark.asyncio
    async def test_create_branch_success(self, session_manager, mock_table):
        """create_branch returns a new branch item_id."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.side_effect = [
            {"Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}},
            {
                "Item": {
                    "PK": "USER#user-1",
                    "SK": "SESSION#s1#ITEM#parent-1",
                    "branch_count": 3,
                    "image_url": "https://img.example.com/1.png",
                    "created_at": "2024-01-15T10:00:00+00:00",
                }
            },
        ]

        branch_id = await session_manager.create_branch("user-1", "s1", "parent-1")

        assert branch_id is not None
        assert len(branch_id) == 36  # UUID
        # Should have called update_item to increment branch_count
        mock_table.update_item.assert_called_once()
        # Should have called put_item to create the branch item
        mock_table.put_item.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_branch_rejects_at_10(self, session_manager, mock_table):
        """create_branch raises 409 when parent already has 10 branches."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.side_effect = [
            {"Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}},
            {
                "Item": {
                    "PK": "USER#user-1",
                    "SK": "SESSION#s1#ITEM#parent-1",
                    "branch_count": 10,
                    "image_url": "https://img.example.com/1.png",
                    "created_at": "2024-01-15T10:00:00+00:00",
                }
            },
        ]

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.create_branch("user-1", "s1", "parent-1")

        assert exc_info.value.status_code == 409
        assert "10" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_create_branch_parent_not_found_raises_404(
        self, session_manager, mock_table
    ):
        """create_branch raises 404 when parent item doesn't exist."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.side_effect = [
            {"Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}},
            {},  # Parent not found
        ]

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.create_branch("user-1", "s1", "missing-parent")

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_create_branch_expired_session_raises_410(
        self, session_manager, mock_table
    ):
        """create_branch raises 410 when session is expired."""
        expired_ttl = int(time.time()) - 100
        mock_table.get_item.return_value = {
            "Item": {"ttl": expired_ttl, "created_at": "2024-01-14T10:00:00+00:00"}
        }

        with pytest.raises(HTTPException) as exc_info:
            await session_manager.create_branch("user-1", "s1", "parent-1")

        assert exc_info.value.status_code == 410

    @pytest.mark.asyncio
    async def test_create_branch_sets_parent_id(self, session_manager, mock_table):
        """create_branch sets parent_id on the new branch item."""
        future_ttl = int(time.time()) + 86400
        mock_table.get_item.side_effect = [
            {"Item": {"ttl": future_ttl, "created_at": "2024-01-15T10:00:00+00:00"}},
            {
                "Item": {
                    "PK": "USER#user-1",
                    "SK": "SESSION#s1#ITEM#parent-1",
                    "branch_count": 0,
                    "image_url": "https://img.example.com/1.png",
                    "created_at": "2024-01-15T10:00:00+00:00",
                }
            },
        ]

        await session_manager.create_branch("user-1", "s1", "parent-1")

        put_item_args = mock_table.put_item.call_args[1]["Item"]
        assert put_item_args["parent_id"] == "parent-1"
        assert put_item_args["item_type"] == "branch"


class TestKeyFormats:
    """Tests for key format helpers."""

    def test_partition_key_format(self, session_manager):
        """PK follows USER#{user_id} format."""
        assert session_manager._make_pk("abc-123") == "USER#abc-123"

    def test_sort_key_format(self, session_manager):
        """SK follows SESSION#{session_id}#ITEM#{item_id} format."""
        result = session_manager._make_sk("sess-1", "item-1")
        assert result == "SESSION#sess-1#ITEM#item-1"

    def test_ttl_computation(self, session_manager):
        """TTL is created_at timestamp + 86400."""
        dt = datetime(2024, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
        expected = int(dt.timestamp()) + 86400
        assert session_manager._compute_ttl(dt) == expected
