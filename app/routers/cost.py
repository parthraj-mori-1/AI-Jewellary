"""Cost estimation router endpoints.

Provides endpoints for estimating material costs of jewelry designs
using live spot prices, adjusting resource quantities, and toggling
between INR and USD currencies.
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.config.settings import get_settings
from app.middleware.auth import get_current_user
from app.models.cost import CostAdjustmentRequest, CostEstimationResponse
from app.models.enums import Currency
from app.services.cost_estimator import CostEstimatorService
from app.services.session_manager import SessionManager

router = APIRouter(prefix="/cost", tags=["Cost Estimation"])


# --- Dependency factories ---


def _get_session_manager() -> SessionManager:
    """Create a SessionManager instance with current settings."""
    return SessionManager(get_settings())


def _get_cost_estimator() -> CostEstimatorService:
    """Create a CostEstimatorService instance with current settings."""
    return CostEstimatorService(get_settings())


@router.get("/prices")
async def get_live_prices(user_id: str = Depends(get_current_user)):
    """Get current live spot prices for all supported materials.

    Returns a dict of material prices in both INR and USD.
    No session or design reference needed.
    """
    from app.services.price_service import PriceService
    price_service = PriceService(get_settings())
    prices = await price_service.fetch_prices()
    return prices


# --- Endpoints ---


@router.get("/estimate/{design_id}", response_model=CostEstimationResponse)
async def get_cost_estimate(
    design_id: str,
    currency: Currency = Query(Currency.INR, description="Currency for cost display (INR or USD)"),
    user_id: str = Depends(get_current_user),
):
    """Get cost estimate for a design based on identified resources.

    Fetches current spot prices and calculates estimated material cost
    for the specified design. Uses the resource identification data
    stored in the session.

    Args:
        design_id: The design image ID to estimate costs for.
        currency: Target currency (INR default, or USD).

    Returns:
        CostEstimationResponse with per-resource costs and total.

    Raises:
        HTTPException(404): If the design is not found in the session.
        HTTPException(404): If no resource identification data exists for the design.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()
    cost_estimator = _get_cost_estimator()

    # Get active session
    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    # Retrieve the session and find the design item
    session = await session_manager.get_session(user_id, active_session_id)
    design_item = None
    for item in session.items:
        if item.item_id == design_id:
            design_item = item
            break

    if design_item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Design '{design_id}' not found in session.",
        )

    # Look for resource identification data in session metadata
    resources = _extract_resources_from_session(session, design_id)
    if not resources:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No resource identification data found for design '{design_id}'. "
                "Please run resource identification first."
            ),
        )

    # Calculate cost estimate
    response = await cost_estimator.estimate_cost(design_id, resources, currency)
    return response


@router.put("/adjust", response_model=CostEstimationResponse)
async def adjust_cost(
    request: CostAdjustmentRequest,
    user_id: str = Depends(get_current_user),
):
    """Adjust resource quantity and recalculate cost estimate.

    Allows the user to modify the carat value or weight (volume) for
    any identified material and receive an updated cost estimate
    within 2 seconds.

    Args:
        request: CostAdjustmentRequest with design_id, resource_name,
                 new_quantity, and currency.

    Returns:
        Updated CostEstimationResponse with recalculated totals.

    Raises:
        HTTPException(404): If the design is not found in the session.
        HTTPException(404): If no resource identification data exists.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()
    cost_estimator = _get_cost_estimator()

    # Get active session
    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    # Retrieve the session and find the design item
    session = await session_manager.get_session(user_id, active_session_id)
    design_item = None
    for item in session.items:
        if item.item_id == request.design_image_id:
            design_item = item
            break

    if design_item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Design '{request.design_image_id}' not found in session.",
        )

    # Get resource identification data
    resources = _extract_resources_from_session(session, request.design_image_id)
    if not resources:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No resource identification data found for design '{request.design_image_id}'. "
                "Please run resource identification first."
            ),
        )

    # Populate the service cache with resources, then adjust
    cost_estimator._resource_cache[request.design_image_id] = list(resources)

    try:
        response = await cost_estimator.adjust_cost(
            design_image_id=request.design_image_id,
            resource_name=request.resource_name,
            new_quantity=request.new_quantity,
            currency=request.currency,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return response


@router.get("/currency/{currency}", response_model=CostEstimationResponse)
async def toggle_currency(
    currency: Currency,
    design_id: str = Query(..., description="The design image ID to get cost estimate for"),
    user_id: str = Depends(get_current_user),
):
    """Get cost estimate in a different currency.

    Recalculates and displays all cost values in the selected currency
    (INR or USD) within 2 seconds.

    Args:
        currency: The target currency (INR or USD).
        design_id: The design image ID to get the estimate for.

    Returns:
        CostEstimationResponse in the specified currency.

    Raises:
        HTTPException(404): If the design is not found in the session.
        HTTPException(404): If no resource identification data exists.
        HTTPException(410): If the session has expired.
    """
    session_manager = _get_session_manager()
    cost_estimator = _get_cost_estimator()

    # Get active session
    active_session_id = await session_manager.get_active_session_id(user_id)
    if active_session_id is None:
        raise HTTPException(
            status_code=410,
            detail="No active session found. Please start a new session.",
        )

    # Retrieve the session and find the design item
    session = await session_manager.get_session(user_id, active_session_id)
    design_item = None
    for item in session.items:
        if item.item_id == design_id:
            design_item = item
            break

    if design_item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Design '{design_id}' not found in session.",
        )

    # Get resource identification data
    resources = _extract_resources_from_session(session, design_id)
    if not resources:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No resource identification data found for design '{design_id}'. "
                "Please run resource identification first."
            ),
        )

    # Recalculate in the target currency
    response = await cost_estimator.convert_currency(design_id, resources, currency)
    return response


# --- Helper functions ---


def _extract_resources_from_session(session, design_id: str):
    """Extract identified resources for a design from session data.

    Looks for resource identification items in the session that reference
    the given design_id, and reconstructs IdentifiedResource objects from
    stored metadata.

    Args:
        session: The user's session object.
        design_id: The design image ID to find resources for.

    Returns:
        List of IdentifiedResource objects, or empty list if not found.
    """
    from app.models.enums import ResourceType
    from app.models.resource import IdentifiedResource

    resources = []

    for item in session.items:
        # Resource identification items reference the design in metadata
        if item.item_type == "resource_id" and item.metadata.get("design_image_id") == design_id:
            resource_list = item.metadata.get("resources", [])
            for res_data in resource_list:
                try:
                    resource = IdentifiedResource(
                        name=res_data.get("name", ""),
                        type=ResourceType(res_data.get("type", "metal")),
                        confidence=float(res_data.get("confidence", 0.0)),
                        estimated_weight_grams=_parse_tuple(res_data.get("estimated_weight_grams")),
                        estimated_carat=_parse_tuple(res_data.get("estimated_carat")),
                        is_unidentified=res_data.get("is_unidentified", False),
                    )
                    resources.append(resource)
                except (ValueError, TypeError):
                    continue
            break

    return resources


def _parse_tuple(value) -> tuple[float, float] | None:
    """Parse a tuple value from session metadata.

    Args:
        value: A list/tuple of two numbers, or None.

    Returns:
        A tuple of two floats, or None.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return (float(value[0]), float(value[1]))
    return None
