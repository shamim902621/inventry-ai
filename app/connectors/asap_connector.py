from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import MAX_DATA_RECORDS
from app.db.models import InventoryRecord, Product, PurchaseOrder, Shipment, Supplier, Warehouse


_VALID_SHIPMENT_STATUSES = {
    "delayed",
    "revised eta",
    "in transit",
    "confirmed",
    "delivered",
}


def _validate_limit(limit: int) -> int:
    if not 1 <= limit <= MAX_DATA_RECORDS:
        raise ValueError(f"limit must be between 1 and {MAX_DATA_RECORDS}.")
    return limit


async def get_asap_inventory(
    session: AsyncSession,
    *,
    warehouse: str | None = None,
    limit: int = MAX_DATA_RECORDS,
) -> list[dict[str, object]]:
    if warehouse is not None and (not warehouse.strip() or len(warehouse) > 100):
        raise ValueError("warehouse must contain 1 to 100 characters.")
    statement = (
        select(InventoryRecord, Product, Warehouse)
        .join(Product, InventoryRecord.product_id == Product.id)
        .join(Warehouse, InventoryRecord.warehouse_id == Warehouse.id)
        .order_by(Warehouse.name, Product.product_code)
        .limit(_validate_limit(limit))
    )
    if warehouse is not None:
        statement = statement.where(Warehouse.name.ilike(f"%{warehouse.strip()}%"))
    rows = (await session.execute(statement)).all()
    return [
        {
            "product_code": product.product_code,
            "product_name": product.name,
            "warehouse_id": warehouse_record.id,
            "warehouse": warehouse_record.name,
            "city": warehouse_record.city,
            "quantity_on_hand": inventory.quantity_on_hand,
            "reserved_quantity": inventory.reserved_quantity,
            "available_quantity": max(
                inventory.quantity_on_hand - inventory.reserved_quantity,
                0,
            ),
            "minimum_stock": inventory.minimum_stock,
        }
        for inventory, product, warehouse_record in rows
    ]


async def get_asap_shipments(
    session: AsyncSession,
    *,
    status: str | None = None,
    limit: int = MAX_DATA_RECORDS,
) -> list[dict[str, object]]:
    statement = (
        select(Shipment, PurchaseOrder, Supplier, Product)
        .join(PurchaseOrder, Shipment.purchase_order_id == PurchaseOrder.id)
        .join(Supplier, PurchaseOrder.supplier_id == Supplier.id)
        .join(Product, PurchaseOrder.product_id == Product.id)
        .order_by(Shipment.shipment_number)
        .limit(_validate_limit(limit))
    )
    if status is not None:
        normalized_status = status.casefold()
        if normalized_status not in _VALID_SHIPMENT_STATUSES:
            raise ValueError("status is not a supported shipment status.")
        statement = statement.where(func.lower(Shipment.status) == normalized_status)
    rows = (await session.execute(statement)).all()
    return [
        {
            "shipment_number": shipment.shipment_number,
            "po_number": order.po_number,
            "supplier_name": supplier.name,
            "product_code": product.product_code,
            "status": shipment.status,
            "carrier": shipment.carrier,
            "estimated_arrival": shipment.estimated_arrival.isoformat(),
        }
        for shipment, order, supplier, product in rows
    ]


async def get_warehouse_inventory(
    session: AsyncSession,
    *,
    warehouse: str,
    limit: int = MAX_DATA_RECORDS,
) -> list[dict[str, object]]:
    if not warehouse.strip() or len(warehouse) > 100:
        raise ValueError("warehouse must contain 1 to 100 characters.")
    return await get_asap_inventory(session, warehouse=warehouse, limit=limit)
