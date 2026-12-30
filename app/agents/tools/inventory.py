from app.connectors.asap_connector import get_asap_inventory, get_warehouse_inventory
from app.db.session import get_session_factory


async def get_warehouse_inventory_records(
    warehouse: str | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, object]]:
    if warehouse is not None and (not warehouse.strip() or len(warehouse) > 100):
        raise ValueError("warehouse must contain 1 to 100 characters.")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    async with get_session_factory()() as session:
        if warehouse:
            return await get_warehouse_inventory(session, warehouse=warehouse, limit=limit)
        return await get_asap_inventory(session, limit=limit)


async def get_low_stock_products(
    warehouse: str | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, object]]:
    records = await get_warehouse_inventory_records(warehouse, limit=limit)
    return [
        {
            **record,
            "shortage_quantity": max(
                int(record["minimum_stock"]) - int(record["available_quantity"]),
                0,
            ),
        }
        for record in records
        if int(record["available_quantity"]) < int(record["minimum_stock"])
    ]


async def calculate_stock_shortage(
    warehouse: str | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, object]]:
    return await get_low_stock_products(warehouse, limit=limit)


async def get_reorder_recommendations(
    warehouse: str | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, object]]:
    shortages = await get_low_stock_products(warehouse, limit=limit)
    return [
        {
            **record,
            "recommended_reorder_quantity": record["shortage_quantity"],
        }
        for record in shortages
    ]

