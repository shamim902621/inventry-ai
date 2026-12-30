from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import MAX_DATA_RECORDS
from app.db.models import Product, PurchaseOrder, Supplier


_VALID_PO_STATUSES = {
    "delayed",
    "quantity discrepancy",
    "confirmed",
    "in transit",
    "delivered",
}


def _validate_limit(limit: int) -> int:
    if not 1 <= limit <= MAX_DATA_RECORDS:
        raise ValueError(f"limit must be between 1 and {MAX_DATA_RECORDS}.")
    return limit


async def get_oracle_suppliers(
    session: AsyncSession,
    *,
    limit: int = MAX_DATA_RECORDS,
) -> list[dict[str, object]]:
    result = await session.scalars(
        select(Supplier).order_by(Supplier.id).limit(_validate_limit(limit))
    )
    return [
        {
            "supplier_id": supplier.id,
            "name": supplier.name,
            "country": supplier.country,
            "contact_email": supplier.contact_email,
            "performance_rating": float(supplier.performance_rating),
        }
        for supplier in result
    ]


async def get_oracle_products(
    session: AsyncSession,
    *,
    product_code: str | None = None,
    limit: int = MAX_DATA_RECORDS,
) -> list[dict[str, object]]:
    statement = select(Product).order_by(Product.product_code).limit(_validate_limit(limit))
    if product_code is not None:
        normalized = product_code.strip().upper()
        if not normalized or len(normalized) > 32:
            raise ValueError("product_code must contain 1 to 32 characters.")
        statement = statement.where(Product.product_code == normalized)
    result = await session.scalars(statement)
    return [
        {
            "product_id": str(product.id),
            "product_code": product.product_code,
            "name": product.name,
            "category": product.category,
            "unit": product.unit,
        }
        for product in result
    ]


async def get_purchase_orders(
    session: AsyncSession,
    *,
    status: str | None = None,
    po_number: str | None = None,
    limit: int = MAX_DATA_RECORDS,
) -> list[dict[str, object]]:
    statement = (
        select(PurchaseOrder, Supplier, Product)
        .join(Supplier, PurchaseOrder.supplier_id == Supplier.id)
        .join(Product, PurchaseOrder.product_id == Product.id)
        .order_by(PurchaseOrder.po_number)
        .limit(_validate_limit(limit))
    )
    if status is not None:
        if status not in _VALID_PO_STATUSES:
            raise ValueError("status is not a supported purchase-order status.")
        statement = statement.where(PurchaseOrder.status == status)
    if po_number is not None:
        normalized = po_number.strip().upper()
        if not normalized or len(normalized) > 32:
            raise ValueError("po_number must contain 1 to 32 characters.")
        statement = statement.where(PurchaseOrder.po_number == normalized)
    rows = (await session.execute(statement)).all()
    return [
        {
            "po_number": order.po_number,
            "supplier_id": supplier.id,
            "supplier_name": supplier.name,
            "product_code": product.product_code,
            "product_name": product.name,
            "quantity": order.quantity,
            "received_quantity": order.received_quantity,
            "outstanding_quantity": max(order.quantity - order.received_quantity, 0),
            "order_date": order.order_date.isoformat(),
            "expected_delivery": order.expected_delivery.isoformat(),
            "status": order.status,
        }
        for order, supplier, product in rows
    ]
