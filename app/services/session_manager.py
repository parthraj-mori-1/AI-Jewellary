"""DynamoDB session manager service for design session persistence."""

import time
import uuid
from datetime import datetime, timezone
from typing import Optional

import boto3
from boto3.dynamodb.conditions import Key
from fastapi import HTTPException

from app.config.settings import Settings
from app.models.session import Session, SessionItem


class SessionManager:
    """Manages DynamoDB session state per user.

    Stores design history, selections, and branching state using
    single-table design with composite keys.
    """

    def __init__(self, settings: Settings):
        self._settings = settings
        self._table_name = settings.dynamodb_sessions_table
        self._max_items = settings.session_max_items
        self._max_branches = settings.session_max_branches_per_parent
        self._ttl_seconds = settings.session_ttl_seconds

        if settings.aws_profile:
            session = boto3.Session(
                profile_name=settings.aws_profile,
                region_name=settings.aws_region,
            )
        elif settings.aws_access_key_id and settings.aws_secret_access_key:
            session = boto3.Session(
                region_name=settings.aws_region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
                aws_session_token=settings.aws_session_token or None,
            )
        else:
            session = boto3.Session(region_name=settings.aws_region)

        dynamodb = session.resource("dynamodb")
        self._table = dynamodb.Table(self._table_name)

    def _make_pk(self, user_id: str) -> str:
        """Build partition key from user ID."""
        return f"USER#{user_id}"

    def _make_sk(self, session_id: str, item_id: str) -> str:
        """Build sort key from session and item IDs."""
        return f"SESSION#{session_id}#ITEM#{item_id}"

    def _compute_ttl(self, created_at: datetime) -> int:
        """Compute TTL as created_at + 86400 seconds."""
        return int(created_at.timestamp()) + self._ttl_seconds

    def _is_expired(self, ttl: int) -> bool:
        """Check if a session item has expired based on its TTL."""
        return int(time.time()) > ttl

    async def create_session(self, user_id: str) -> str:
        """Create a new session and return session_id.

        Writes a session metadata item to DynamoDB.
        """
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        ttl = self._compute_ttl(now)

        # Write a session metadata marker item
        self._table.put_item(
            Item={
                "PK": self._make_pk(user_id),
                "SK": self._make_sk(session_id, "__metadata__"),
                "item_type": "session_metadata",
                "image_url": "",
                "metadata": {},
                "is_selected": False,
                "parent_id": None,
                "branch_count": 0,
                "created_at": now.isoformat(),
                "ttl": ttl,
                "GSI1PK": f"SESSION#{session_id}",
                "GSI1SK": f"CREATED#{now.isoformat()}",
            }
        )

        return session_id

    async def add_item(
        self, user_id: str, session_id: str, item: SessionItem
    ) -> SessionItem:
        """Add item to session.

        Raises:
            HTTPException(409): If 50 items limit is exceeded.
            HTTPException(410): If session has expired.
        """
        # Check if session exists and is not expired
        await self._validate_session_active(user_id, session_id)

        # Count existing items in session (excluding metadata marker)
        current_count = await self._count_session_items(user_id, session_id)
        if current_count >= self._max_items:
            raise HTTPException(
                status_code=409,
                detail=f"Session item limit reached. Maximum {self._max_items} items per session.",
            )

        now = datetime.now(timezone.utc)
        ttl = self._compute_ttl(item.created_at)

        self._table.put_item(
            Item={
                "PK": self._make_pk(user_id),
                "SK": self._make_sk(session_id, item.item_id),
                "item_type": item.item_type,
                "image_url": item.image_url,
                "metadata": item.metadata,
                "is_selected": item.is_selected,
                "parent_id": item.parent_id,
                "branch_count": 0,
                "created_at": item.created_at.isoformat(),
                "ttl": ttl,
                "GSI1PK": f"SESSION#{session_id}",
                "GSI1SK": f"CREATED#{item.created_at.isoformat()}",
            }
        )

        return item

    async def get_session(self, user_id: str, session_id: str) -> Session:
        """Get session with all items.

        Raises:
            HTTPException(410): If session has expired.
        """
        pk = self._make_pk(user_id)
        sk_prefix = f"SESSION#{session_id}#ITEM#"

        response = self._table.query(
            KeyConditionExpression=Key("PK").eq(pk)
            & Key("SK").begins_with(sk_prefix)
        )

        items_data = response.get("Items", [])

        if not items_data:
            raise HTTPException(
                status_code=410,
                detail="Session has expired or does not exist. Please start a new session.",
            )

        # Check expiry using the first item's TTL
        first_item = items_data[0]
        if self._is_expired(int(first_item["ttl"])):
            raise HTTPException(
                status_code=410,
                detail="Session has expired. Please start a new session.",
            )

        # Build session from items, excluding metadata marker
        session_items: list[SessionItem] = []
        session_created_at = None
        session_ttl = 0
        branches: dict[str, list[str]] = {}

        for item_data in items_data:
            item_type = item_data.get("item_type", "")

            if item_type == "session_metadata":
                session_created_at = datetime.fromisoformat(
                    item_data["created_at"]
                )
                session_ttl = int(item_data["ttl"])
                continue

            session_item = SessionItem(
                item_id=item_data["SK"].split("#ITEM#")[1],
                item_type=item_data["item_type"],
                image_url=item_data["image_url"],
                metadata=item_data.get("metadata", {}),
                created_at=datetime.fromisoformat(item_data["created_at"]),
                is_selected=item_data.get("is_selected", False),
                parent_id=item_data.get("parent_id"),
            )
            session_items.append(session_item)

            # Track branches
            parent_id = item_data.get("parent_id")
            if parent_id:
                if parent_id not in branches:
                    branches[parent_id] = []
                branches[parent_id].append(session_item.item_id)

        if session_created_at is None:
            session_created_at = datetime.now(timezone.utc)
            session_ttl = self._compute_ttl(session_created_at)

        return Session(
            user_id=user_id,
            items=session_items,
            created_at=session_created_at,
            ttl=session_ttl,
            branches=branches,
        )

    async def select_item(
        self, user_id: str, session_id: str, item_id: str
    ) -> None:
        """Mark item as selected (idempotent).

        Raises:
            HTTPException(404): If item not found.
            HTTPException(410): If session has expired.
        """
        await self._validate_session_active(user_id, session_id)

        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, item_id)

        # Check item exists
        response = self._table.get_item(Key={"PK": pk, "SK": sk})
        item_data = response.get("Item")

        if not item_data:
            raise HTTPException(
                status_code=404,
                detail=f"Item '{item_id}' not found in session.",
            )

        # Idempotent update - set is_selected to True
        self._table.update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression="SET is_selected = :val",
            ExpressionAttributeValues={":val": True},
        )

    async def unselect_item(
        self, user_id: str, session_id: str, item_id: str
    ) -> None:
        """Unmark item as selected.

        Raises:
            HTTPException(404): If item not found.
            HTTPException(410): If session has expired.
        """
        await self._validate_session_active(user_id, session_id)

        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, item_id)

        response = self._table.get_item(Key={"PK": pk, "SK": sk})
        if not response.get("Item"):
            raise HTTPException(
                status_code=404,
                detail=f"Item '{item_id}' not found in session.",
            )

        self._table.update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression="SET is_selected = :val",
            ExpressionAttributeValues={":val": False},
        )

    async def create_branch(
        self, user_id: str, session_id: str, parent_item_id: str
    ) -> str:
        """Create branch from item.

        Returns:
            The new branch item_id.

        Raises:
            HTTPException(404): If parent item not found.
            HTTPException(409): If 10 branches per parent exceeded.
            HTTPException(410): If session has expired.
        """
        await self._validate_session_active(user_id, session_id)

        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, parent_item_id)

        # Get parent item to check branch count
        response = self._table.get_item(Key={"PK": pk, "SK": sk})
        parent_data = response.get("Item")

        if not parent_data:
            raise HTTPException(
                status_code=404,
                detail=f"Parent item '{parent_item_id}' not found in session.",
            )

        current_branch_count = int(parent_data.get("branch_count", 0))
        if current_branch_count >= self._max_branches:
            raise HTTPException(
                status_code=409,
                detail=f"Branching limit reached. Maximum {self._max_branches} branches per parent item.",
            )

        # Increment branch count on parent
        self._table.update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression="SET branch_count = :val",
            ExpressionAttributeValues={":val": current_branch_count + 1},
        )

        # Create new branch item
        branch_item_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        ttl = self._compute_ttl(
            datetime.fromisoformat(parent_data["created_at"])
        )

        self._table.put_item(
            Item={
                "PK": pk,
                "SK": self._make_sk(session_id, branch_item_id),
                "item_type": "branch",
                "image_url": parent_data.get("image_url", ""),
                "metadata": {"branched_from": parent_item_id},
                "is_selected": False,
                "parent_id": parent_item_id,
                "branch_count": 0,
                "created_at": now.isoformat(),
                "ttl": ttl,
                "GSI1PK": f"SESSION#{session_id}",
                "GSI1SK": f"CREATED#{now.isoformat()}",
            }
        )

        return branch_item_id

    async def get_active_session_id(self, user_id: str) -> Optional[str]:
        """Find the most recent active (non-expired) session for a user.

        Returns:
            The session_id if an active session exists, None otherwise.
        """
        pk = self._make_pk(user_id)

        # Query all items for this user to find session metadata markers
        response = self._table.query(
            KeyConditionExpression=Key("PK").eq(pk),
            FilterExpression="item_type = :meta_type",
            ExpressionAttributeValues={":meta_type": "session_metadata"},
            ScanIndexForward=False,  # Most recent first
        )

        items = response.get("Items", [])

        for item in items:
            ttl = int(item.get("ttl", 0))
            if not self._is_expired(ttl):
                # Extract session_id from the sort key
                # SK format: SESSION#{session_id}#ITEM#__metadata__
                sk = item.get("SK", "")
                parts = sk.split("#")
                if len(parts) >= 2:
                    return parts[1]

        return None

    async def set_session_metadata(
        self, user_id: str, session_id: str, key: str, value: str
    ) -> None:
        """Store a metadata key-value pair on the session.

        Used for storing state like the user's try-on photo key for reuse.

        Args:
            user_id: Cognito user ID.
            session_id: Active session ID.
            key: Metadata key name.
            value: Metadata value to store.
        """
        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, "__metadata__")

        self._table.update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression="SET metadata.#k = :v",
            ExpressionAttributeNames={"#k": key},
            ExpressionAttributeValues={":v": value},
        )

    async def get_session_metadata(
        self, user_id: str, session_id: str, key: str
    ) -> Optional[str]:
        """Retrieve a metadata value from the session.

        Args:
            user_id: Cognito user ID.
            session_id: Active session ID.
            key: Metadata key name.

        Returns:
            The stored value, or None if not found.
        """
        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, "__metadata__")

        response = self._table.get_item(Key={"PK": pk, "SK": sk})
        item = response.get("Item")

        if not item:
            return None

        metadata = item.get("metadata", {})
        return metadata.get(key)

    async def delete_item(
        self, user_id: str, session_id: str, item_id: str
    ) -> None:
        """Delete an item from the session.

        Raises:
            HTTPException(404): If item not found.
            HTTPException(410): If session has expired.
        """
        await self._validate_session_active(user_id, session_id)

        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, item_id)

        # Check item exists
        response = self._table.get_item(Key={"PK": pk, "SK": sk})
        if not response.get("Item"):
            raise HTTPException(
                status_code=404, detail=f"Item '{item_id}' not found."
            )

        # Delete the item
        self._table.delete_item(Key={"PK": pk, "SK": sk})

    async def _validate_session_active(
        self, user_id: str, session_id: str
    ) -> None:
        """Validate that a session exists and has not expired.

        Raises:
            HTTPException(410): If session has expired or doesn't exist.
        """
        pk = self._make_pk(user_id)
        sk = self._make_sk(session_id, "__metadata__")

        response = self._table.get_item(Key={"PK": pk, "SK": sk})
        metadata = response.get("Item")

        if not metadata:
            raise HTTPException(
                status_code=410,
                detail="Session has expired or does not exist. Please start a new session.",
            )

        if self._is_expired(int(metadata["ttl"])):
            raise HTTPException(
                status_code=410,
                detail="Session has expired. Please start a new session.",
            )

    async def _count_session_items(
        self, user_id: str, session_id: str
    ) -> int:
        """Count actual items in a session (excluding metadata marker)."""
        pk = self._make_pk(user_id)
        sk_prefix = f"SESSION#{session_id}#ITEM#"

        response = self._table.query(
            KeyConditionExpression=Key("PK").eq(pk)
            & Key("SK").begins_with(sk_prefix),
            Select="COUNT",
        )

        # Subtract 1 for the metadata marker item
        count = response.get("Count", 0)
        return max(0, count - 1)
