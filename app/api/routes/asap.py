from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import MAX_DATA_RECORDS
from app.db.models import InventoryRecord, Product, Shipment, Warehouse, PurchaseOrder, Supplier
from app.db.session import get_db
from app.schemas.data import (
    InventoryCreate,
    InventoryResponse,
    InventoryUpdate,
    ShipmentCreate,
    ShipmentResponse,
    ShipmentUpdate,
    WarehouseCreate,
    WarehouseResponse,
    WarehouseUpdate,
)


router = APIRouter(prefix="/asap", tags=["ASAP Inventory"])


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail="The change conflicts with an existing identifier or related record.",
    )


async def _inventory_rows(
    session: AsyncSession,
    *,
    limit: int,
    record_id: UUID | None = None,
) -> list[dict[str, object]]:
    statement = (
        select(InventoryRecord, Product, Warehouse)
        .join(Product, InventoryRecord.product_id == Product.id)
        .join(Warehouse, InventoryRecord.warehouse_id == Warehouse.id)
        .order_by(Warehouse.name, Product.product_code)
        .limit(limit)
    )
    if record_id is not None:
        statement = statement.where(InventoryRecord.id == record_id)
    rows = (await session.execute(statement)).all()
    return [
        {
            "id": record.id,
            "product_id": record.product_id,
            "product_code": product.product_code,
            "product_name": product.name,
            "warehouse_id": record.warehouse_id,
            "warehouse_name": warehouse.name,
            "city": warehouse.city,
            "quantity_on_hand": record.quantity_on_hand,
            "reserved_quantity": record.reserved_quantity,
            "minimum_stock": record.minimum_stock,
            "available_quantity": max(record.quantity_on_hand - record.reserved_quantity, 0),
        }
        for record, product, warehouse in rows
    ]


async def _shipment_rows(
    session: AsyncSession,
    *,
    limit: int,
    shipment_id: UUID | None = None,
) -> list[dict[str, object]]:
    statement = (
        select(Shipment, PurchaseOrder, Supplier)
        .join(PurchaseOrder, Shipment.purchase_order_id == PurchaseOrder.id)
        .join(Supplier, PurchaseOrder.supplier_id == Supplier.id)
        .order_by(Shipment.shipment_number)
        .limit(limit)
    )
    if shipment_id is not None:
        statement = statement.where(Shipment.id == shipment_id)
    rows = (await session.execute(statement)).all()
    return [
        {
            "id": shipment.id,
            "shipment_number": shipment.shipment_number,
            "purchase_order_id": shipment.purchase_order_id,
            "po_number": order.po_number,
            "supplier_name": supplier.name,
            "carrier": shipment.carrier,
            "status": shipment.status,
            "estimated_arrival": shipment.estimated_arrival,
        }
        for shipment, order, supplier in rows
    ]


@router.get("/warehouses", response_model=list[WarehouseResponse])
async def list_warehouses(
    limit: int = Query(default=MAX_DATA_RECORDS, ge=1, le=MAX_DATA_RECORDS),
    session: AsyncSession = Depends(get_db),
) -> list[Warehouse]:
    result = await session.scalars(select(Warehouse).order_by(Warehouse.name).limit(limit))
    return list(result)


@router.post("/warehouses", response_model=WarehouseResponse, status_code=201)
async def create_warehouse(
    request: WarehouseCreate,
    session: AsyncSession = Depends(get_db),
) -> Warehouse:
    warehouse = Warehouse(**request.model_dump())
    session.add(warehouse)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    await session.refresh(warehouse)
    return warehouse


@router.put("/warehouses/{warehouse_id}", response_model=WarehouseResponse)
async def update_warehouse(
    warehouse_id: str,
    request: WarehouseUpdate,
    session: AsyncSession = Depends(get_db),
) -> Warehouse:
    warehouse = await session.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise HTTPException(status_code=404, detail="Warehouse not found.")
    for field, value in request.model_dump().items():
        setattr(warehouse, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    await session.refresh(warehouse)
    return warehouse


@router.delete("/warehouses/{warehouse_id}")
async def delete_warehouse(
    warehouse_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    warehouse = await session.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise HTTPException(status_code=404, detail="Warehouse not found.")
    await session.delete(warehouse)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    return {"deleted": True}


@router.get("/inventory", response_model=list[InventoryResponse])
async def list_inventory(
    limit: int = Query(default=MAX_DATA_RECORDS, ge=1, le=MAX_DATA_RECORDS),
    warehouse: str | None = Query(default=None, max_length=100),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    rows = await _inventory_rows(session, limit=limit)
    if warehouse:
        needle = warehouse.casefold().strip()
        rows = [row for row in rows if needle in str(row["warehouse_name"]).casefold()]
    return rows


@router.post("/inventory", response_model=InventoryResponse, status_code=201)
async def create_inventory_record(
    request: InventoryCreate,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    record = InventoryRecord(**request.model_dump())
    session.add(record)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    rows = await _inventory_rows(session, limit=1, record_id=record.id)
    return rows[0]


@router.put("/inventory/{record_id}", response_model=InventoryResponse)
async def update_inventory_record(
    record_id: UUID,
    request: InventoryUpdate,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    record = await session.get(InventoryRecord, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Inventory record not found.")
    for field, value in request.model_dump().items():
        setattr(record, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    rows = await _inventory_rows(session, limit=1, record_id=record.id)
    return rows[0]


@router.delete("/inventory/{record_id}")
async def delete_inventory_record(
    record_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    record = await session.get(InventoryRecord, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Inventory record not found.")
    await session.delete(record)
    await session.commit()
    return {"deleted": True}


@router.get("/shipments", response_model=list[ShipmentResponse])
async def list_shipments(
    limit: int = Query(default=MAX_DATA_RECORDS, ge=1, le=MAX_DATA_RECORDS),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    return await _shipment_rows(session, limit=limit)


@router.post("/shipments", response_model=ShipmentResponse, status_code=201)
async def create_shipment(
    request: ShipmentCreate,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    shipment = Shipment(**request.model_dump())
    session.add(shipment)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    rows = await _shipment_rows(session, limit=1, shipment_id=shipment.id)
    return rows[0]


@router.put("/shipments/{shipment_id}", response_model=ShipmentResponse)
async def update_shipment(
    shipment_id: UUID,
    request: ShipmentUpdate,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    shipment = await session.get(Shipment, shipment_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found.")
    for field, value in request.model_dump().items():
        setattr(shipment, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _conflict() from exc
    rows = await _shipment_rows(session, limit=1, shipment_id=shipment.id)
    return rows[0]


@router.delete("/shipments/{shipment_id}")
async def delete_shipment(
    shipment_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    shipment = await session.get(Shipment, shipment_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found.")
    await session.delete(shipment)
    await session.commit()
    return {"deleted": True}
