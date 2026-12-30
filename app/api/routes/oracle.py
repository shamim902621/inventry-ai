from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import MAX_DATA_RECORDS
from app.db.models import Product, PurchaseOrder, Supplier
from app.db.session import get_db
from app.schemas.data import (
    ProductCreate,
    ProductResponse,
    ProductUpdate,
    PurchaseOrderCreate,
    PurchaseOrderResponse,
    PurchaseOrderUpdate,
    SupplierCreate,
    SupplierResponse,
    SupplierUpdate,
)


router = APIRouter(prefix="/oracle", tags=["Oracle ERP"])


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail="The change conflicts with an existing identifier or related record.",
    )


async def _purchase_order_rows(
    session: AsyncSession,
    *,
    limit: int,
    order_id: UUID | None = None,
) -> list[dict[str, object]]:
    statement = (
        select(PurchaseOrder, Supplier, Product)
        .join(Supplier, PurchaseOrder.supplier_id == Supplier.id)
        .join(Product, PurchaseOrder.product_id == Product.id)
        .order_by(PurchaseOrder.po_number)
        .limit(limit)
    )
    if order_id is not None:
        statement = statement.where(PurchaseOrder.id == order_id)
    rows = (await session.execute(statement)).all()
    return [
        {
            "id": order.id,
            "po_number": order.po_number,
            "supplier_id": order.supplier_id,
            "supplier_name": supplier.name,
            "product_id": order.product_id,
            "product_code": product.product_code,
            "product_name": product.name,
            "quantity": order.quantity,
            "received_quantity": order.received_quantity,
            "order_date": order.order_date,
            "expected_delivery": order.expected_delivery,
            "status": order.status,
        }
        for order, supplier, product in rows
    ]


@router.get("/suppliers", response_model=list[SupplierResponse])
async def list_suppliers(
    limit: int = Query(default=MAX_DATA_RECORDS, ge=1, le=MAX_DATA_RECORDS),
    session: AsyncSession = Depends(get_db),
) -> list[Supplier]:
    result = await session.scalars(select(Supplier).order_by(Supplier.id).limit(limit))
    return list(result)


@router.post("/suppliers", response_model=SupplierResponse, status_code=201)
async def create_supplier(
    request: SupplierCreate,
    session: AsyncSession = Depends(get_db),
) -> Supplier:
    supplier = Supplier(**request.model_dump())
    session.add(supplier)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    await session.refresh(supplier)
    return supplier


@router.put("/suppliers/{supplier_id}", response_model=SupplierResponse)
async def update_supplier(
    supplier_id: str,
    request: SupplierUpdate,
    session: AsyncSession = Depends(get_db),
) -> Supplier:
    supplier = await session.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    for field, value in request.model_dump().items():
        setattr(supplier, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    await session.refresh(supplier)
    return supplier


@router.delete("/suppliers/{supplier_id}")
async def delete_supplier(
    supplier_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    supplier = await session.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    await session.delete(supplier)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    return {"deleted": True}


@router.get("/products", response_model=list[ProductResponse])
async def list_products(
    limit: int = Query(default=MAX_DATA_RECORDS, ge=1, le=MAX_DATA_RECORDS),
    session: AsyncSession = Depends(get_db),
) -> list[Product]:
    result = await session.scalars(
        select(Product).order_by(Product.product_code).limit(limit)
    )
    return list(result)


@router.post("/products", response_model=ProductResponse, status_code=201)
async def create_product(
    request: ProductCreate,
    session: AsyncSession = Depends(get_db),
) -> Product:
    product = Product(**request.model_dump())
    session.add(product)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    await session.refresh(product)
    return product


@router.put("/products/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: UUID,
    request: ProductUpdate,
    session: AsyncSession = Depends(get_db),
) -> Product:
    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    for field, value in request.model_dump().items():
        setattr(product, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    await session.refresh(product)
    return product


@router.delete("/products/{product_id}")
async def delete_product(
    product_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    await session.delete(product)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    return {"deleted": True}


@router.get("/purchase-orders", response_model=list[PurchaseOrderResponse])
async def list_purchase_orders(
    limit: int = Query(default=MAX_DATA_RECORDS, ge=1, le=MAX_DATA_RECORDS),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    return await _purchase_order_rows(session, limit=limit)


@router.post("/purchase-orders", response_model=PurchaseOrderResponse, status_code=201)
async def create_purchase_order(
    request: PurchaseOrderCreate,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    order = PurchaseOrder(**request.model_dump())
    session.add(order)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    rows = await _purchase_order_rows(session, limit=1, order_id=order.id)
    return rows[0]


@router.put("/purchase-orders/{order_id}", response_model=PurchaseOrderResponse)
async def update_purchase_order(
    order_id: UUID,
    request: PurchaseOrderUpdate,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    order = await session.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Purchase order not found.")
    for field, value in request.model_dump().items():
        setattr(order, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    rows = await _purchase_order_rows(session, limit=1, order_id=order.id)
    return rows[0]


@router.delete("/purchase-orders/{order_id}")
async def delete_purchase_order(
    order_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    order = await session.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Purchase order not found.")
    await session.delete(order)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    return {"deleted": True}
