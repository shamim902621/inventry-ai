from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FromAttributes(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SupplierFields(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    country: str = Field(min_length=1, max_length=80)
    contact_email: str = Field(min_length=3, max_length=255)
    performance_rating: Decimal = Field(ge=0, le=5, decimal_places=2)


class SupplierCreate(SupplierFields):
    id: str = Field(min_length=1, max_length=32)


class SupplierUpdate(SupplierFields):
    pass


class SupplierResponse(FromAttributes, SupplierFields):
    id: str


class ProductFields(BaseModel):
    product_code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=80)
    unit: str = Field(min_length=1, max_length=24)


class ProductCreate(ProductFields):
    pass


class ProductUpdate(ProductFields):
    pass


class ProductResponse(FromAttributes, ProductFields):
    id: UUID


class PurchaseOrderFields(BaseModel):
    po_number: str = Field(min_length=1, max_length=32)
    supplier_id: str = Field(min_length=1, max_length=32)
    product_id: UUID
    quantity: int = Field(gt=0, le=1_000_000)
    received_quantity: int = Field(ge=0, le=1_000_000)
    order_date: date
    expected_delivery: date
    status: str = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def received_quantity_does_not_exceed_order(self) -> "PurchaseOrderFields":
        if self.received_quantity > self.quantity:
            raise ValueError("received_quantity cannot exceed the purchase-order quantity.")
        return self


class PurchaseOrderCreate(PurchaseOrderFields):
    pass


class PurchaseOrderUpdate(PurchaseOrderFields):
    pass


class PurchaseOrderResponse(FromAttributes, PurchaseOrderFields):
    id: UUID
    supplier_name: str
    product_code: str
    product_name: str


class WarehouseResponse(FromAttributes):
    id: str
    name: str
    city: str
    country: str


class WarehouseCreate(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=100)
    city: str = Field(min_length=1, max_length=80)
    country: str = Field(min_length=1, max_length=80)


class WarehouseUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    city: str = Field(min_length=1, max_length=80)
    country: str = Field(min_length=1, max_length=80)


class InventoryFields(BaseModel):
    product_id: UUID
    warehouse_id: str = Field(min_length=1, max_length=32)
    quantity_on_hand: int = Field(ge=0, le=1_000_000)
    reserved_quantity: int = Field(ge=0, le=1_000_000)
    minimum_stock: int = Field(ge=0, le=1_000_000)


class InventoryCreate(InventoryFields):
    pass


class InventoryUpdate(InventoryFields):
    pass


class InventoryResponse(FromAttributes, InventoryFields):
    id: UUID
    product_code: str
    product_name: str
    warehouse_name: str
    city: str
    available_quantity: int


class ShipmentFields(BaseModel):
    shipment_number: str = Field(min_length=1, max_length=32)
    purchase_order_id: UUID
    carrier: str = Field(min_length=1, max_length=100)
    status: str = Field(min_length=1, max_length=32)
    estimated_arrival: date


class ShipmentCreate(ShipmentFields):
    pass


class ShipmentUpdate(ShipmentFields):
    pass


class ShipmentResponse(FromAttributes, ShipmentFields):
    id: UUID
    po_number: str
    supplier_name: str


class ConversationSummaryResponse(BaseModel):
    session_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class AgentEventResponse(BaseModel):
    agent_name: str
    status: Literal["completed", "failed", "running"]
    data_source: str
    tool_calls: list[dict[str, Any]]
    duration_ms: int
    error_message: str | None


class AgentRunResponse(BaseModel):
    id: UUID
    session_id: UUID
    user_query: str
    detected_intent: str
    selected_agents: list[str]
    status: Literal["completed", "failed", "running"]
    current_agent: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int
    events: list[AgentEventResponse]
