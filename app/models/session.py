"""Session management models."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class SessionItem(BaseModel):
    """A single item in a user's design session."""

    item_id: str
    item_type: str
    image_url: str
    metadata: dict
    created_at: datetime
    is_selected: bool = False
    parent_id: Optional[str] = None


class Session(BaseModel):
    """User session containing design history and state."""

    user_id: str
    items: list[SessionItem]
    created_at: datetime
    ttl: int
    branches: dict[str, list[str]]
