"""Session management router endpoints.

Provides endpoints for retrieving the current design session,
selecting designs, and creating branches from existing items.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.config.settings import get_settings
from app.middleware.auth import get_current_user
from app.services.session_manager import SessionManager

router = APIRouter(prefix="/session", tags=["Session Management"])


def _get_session_manager() -> SessionManager:
    """Create a SessionManager instance with current settings."""
    return SessionManager(get_settings())


@router.get("")
async def get_session(user_id: str = Depends(get_current_user)):
    """Get the current user's active session.

    Returns the user's most recent active session. If no active session
    exists, creates a new one and returns it.

    Raises:
        HTTPException(410): If the session has expired (handled by creating a new one).
    """
    session_manager = _get_session_manager()

    # Try to find the user's active session by querying their partition key
    active_session_id = await session_manager.get_active_session_id(user_id)

    if active_session_id is None:
        # No active session found, create a new one
        active_session_id = await session_manager.create_session(user_id)

    try:
        session = await session_manager.get_session(user_id, active_session_id)
    except HTTPException as e:
        if e.status_code == 410:
            # Session expired, create a new one
            active_session_id = await session_manager.create_session(user_id)
            session = await session_manager.get_session(user_id, active_session_id)
        else:
            raise

    return {
        "session_id": active_session_id,
        "user_id": session.user_id,
        "items": [item.model_dump() for item in session.items],
        "created_at": session.created_at.isoformat(),
        "ttl": session.ttl,
        "branches": session.branches,
    }


@router.post("/select/{item_id}")
async def select_item(item_id: str, user_id: str = Depends(get_current_user)):
    """Mark a design item as selected (idempotent).

    Marks the specified item as selected, making it available for
    resource identification, cost estimation, and virtual try-on.

    Args:
        item_id: The ID of the item to select.

    Raises:
        HTTPException(404): If the item is not found in the session.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()

    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    await session_manager.select_item(user_id, active_session_id, item_id)

    return {"status": "selected", "item_id": item_id}


@router.post("/unselect/{item_id}")
async def unselect_item(item_id: str, user_id: str = Depends(get_current_user)):
    """Unmark a design item as selected (deactivate it).

    Args:
        item_id: The ID of the item to unselect.
    """
    session_manager = _get_session_manager()

    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found.",
        )

    await session_manager.unselect_item(user_id, active_session_id, item_id)

    return {"status": "unselected", "item_id": item_id}


@router.delete("/item/{item_id}")
async def delete_item(item_id: str, user_id: str = Depends(get_current_user)):
    """Delete an item from the session.

    Args:
        item_id: The ID of the item to delete.

    Raises:
        HTTPException(404): If the item is not found in the session.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()

    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    await session_manager.delete_item(user_id, active_session_id, item_id)

    return {"status": "deleted", "item_id": item_id}


@router.post("/branch/{item_id}")
async def create_branch(item_id: str, user_id: str = Depends(get_current_user)):
    """Create a branch from an existing item.

    Creates an independent branch from the specified parent item,
    allowing the user to explore alternative design directions
    without modifying the original design state.

    Args:
        item_id: The ID of the parent item to branch from.

    Raises:
        HTTPException(404): If the parent item is not found in the session.
        HTTPException(409): If the branching limit (10 per parent) is exceeded.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()

    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    branch_item_id = await session_manager.create_branch(
        user_id, active_session_id, item_id
    )

    return {"status": "branched", "branch_item_id": branch_item_id, "parent_id": item_id}
