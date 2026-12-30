from app.connectors.asap_connector import (
    get_asap_inventory as connector_inventory,
    get_asap_shipments as connector_shipments,
)
from app.connectors.oracle_connector import (
    get_oracle_products as connector_products,
    get_oracle_suppliers as connector_suppliers,
    get_purchase_orders as connector_purchase_orders,
)
from app.db.session import get_session_factory


def _validate_limit(limit: int) -> int:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    return limit


async def get_oracle_suppliers(*, limit: int = 100) -> list[dict[str, object]]:
    async with get_session_factory()() as session:
        return await connector_suppliers(session, limit=_validate_limit(limit))


async def get_oracle_products(*, limit: int = 100) -> list[dict[str, object]]:
    async with get_session_factory()() as session:
        return await connector_products(session, limit=_validate_limit(limit))


async def get_purchase_orders(
    *,
    status: str | None = None,
    po_number: str | None = None,
    limit: int = 100,
) -> list[dict[str, object]]:
    async with get_session_factory()() as session:
        return await connector_purchase_orders(
            session,
            status=status,
            po_number=po_number,
            limit=_validate_limit(limit),
        )


async def get_asap_inventory(
    *,
    warehouse: str | None = None,
    limit: int = 100,
) -> list[dict[str, object]]:
    async with get_session_factory()() as session:
        return await connector_inventory(
            session,
            warehouse=warehouse,
            limit=_validate_limit(limit),
        )


async def get_asap_shipments(
    *,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, object]]:
    async with get_session_factory()() as session:
        return await connector_shipments(
            session,
            status=status,
            limit=_validate_limit(limit),
        )


async def get_product_details(product_code: str) -> list[dict[str, object]]:
    normalized = product_code.strip().upper()
    if not normalized or len(normalized) > 32:
        raise ValueError("product_code must contain 1 to 32 characters.")
    async with get_session_factory()() as session:
        return await connector_products(session, product_code=normalized, limit=1)
