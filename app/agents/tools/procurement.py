from app.connectors.asap_connector import get_asap_shipments
from app.connectors.oracle_connector import get_oracle_suppliers, get_purchase_orders
from app.db.session import get_session_factory


def _validate_limit(limit: int) -> int:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    return limit


async def get_delayed_purchase_orders(*, limit: int = 100) -> list[dict[str, object]]:
    _validate_limit(limit)
    async with get_session_factory()() as session:
        orders = await get_purchase_orders(session, limit=limit)
    return [order for order in orders if order["status"] == "delayed"]


async def get_supplier_performance(*, limit: int = 100) -> list[dict[str, object]]:
    _validate_limit(limit)
    async with get_session_factory()() as session:
        suppliers = await get_oracle_suppliers(session, limit=limit)
        orders = await get_purchase_orders(session, limit=limit)
    by_supplier: dict[str, list[dict[str, object]]] = {}
    for order in orders:
        by_supplier.setdefault(str(order["supplier_id"]), []).append(order)

    return [
        {
            **supplier,
            "purchase_order_count": len(by_supplier.get(str(supplier["supplier_id"]), [])),
            "delayed_order_count": sum(
                order["status"] == "delayed"
                for order in by_supplier.get(str(supplier["supplier_id"]), [])
            ),
        }
        for supplier in suppliers
    ]


async def get_purchase_order_details(po_number: str) -> list[dict[str, object]]:
    normalized = po_number.strip().upper()
    if not normalized or len(normalized) > 32:
        raise ValueError("po_number must contain 1 to 32 characters.")
    async with get_session_factory()() as session:
        orders = await get_purchase_orders(session, limit=100)
    return [order for order in orders if order["po_number"] == normalized]


async def get_shipment_status(
    status: str | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, object]]:
    _validate_limit(limit)
    if status is not None and (not status.strip() or len(status) > 32):
        raise ValueError("status must contain 1 to 32 characters.")
    async with get_session_factory()() as session:
        return await get_asap_shipments(session, status=status, limit=limit)
