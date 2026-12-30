from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.db.models import (
    InventoryRecord,
    Product,
    PurchaseOrder,
    Shipment,
    Supplier,
    Warehouse,
)
from app.db.session import get_session_factory


SUPPLIER_DATA = [
    ("SUP-1001", "ABC Motors", "India", "orders@abcmotors.example", Decimal("4.1")),
    ("SUP-1002", "Northstar Components", "India", "sales@northstar.example", Decimal("4.5")),
    ("SUP-1003", "Meridian Industrial", "India", "supply@meridian.example", Decimal("3.8")),
    ("SUP-1004", "Harborline Parts", "Singapore", "orders@harborline.example", Decimal("4.3")),
    ("SUP-1005", "Summit Packaging", "India", "sales@summitpack.example", Decimal("4.0")),
    ("SUP-1006", "Cedar Electronics", "Japan", "export@cedarelectronics.example", Decimal("4.7")),
    ("SUP-1007", "Bluepeak Materials", "India", "orders@bluepeak.example", Decimal("3.9")),
    ("SUP-1008", "Westbridge Tools", "Germany", "service@westbridge.example", Decimal("4.4")),
    ("SUP-1009", "Redwood Fasteners", "India", "sales@redwoodfasteners.example", Decimal("4.2")),
    ("SUP-1010", "Silverline Textiles", "India", "orders@silverlinetextiles.example", Decimal("3.7")),
    ("SUP-1011", "Evergreen Plastics", "Thailand", "supply@evergreenplastics.example", Decimal("4.0")),
    ("SUP-1012", "Pioneer Bearings", "India", "orders@pioneerbearings.example", Decimal("4.6")),
    ("SUP-1013", "Coastal Cables", "India", "sales@coastalcables.example", Decimal("3.6")),
    ("SUP-1014", "Granite Industrial", "South Korea", "export@graniteindustrial.example", Decimal("4.3")),
    ("SUP-1015", "Orchard Safety Goods", "India", "orders@orchardsafety.example", Decimal("4.1")),
]

PRODUCT_DATA = [
    ("SKU-1001", "Motor assembly", "Automotive", "unit"),
    ("SKU-1002", "Control module", "Electronics", "unit"),
    ("SKU-1003", "Hydraulic pump", "Equipment", "unit"),
    ("SKU-1004", "Protective carton", "Packaging", "case"),
    ("SKU-1005", "Power connector", "Electronics", "unit"),
    ("SKU-1006", "Steel fastener kit", "Hardware", "pack"),
    ("SKU-1007", "Drive belt", "Automotive", "unit"),
    ("SKU-1008", "Industrial bearing", "Equipment", "unit"),
    ("SKU-1009", "Copper cable spool", "Electrical", "spool"),
    ("SKU-1010", "Safety glove case", "Safety", "case"),
    ("SKU-1011", "Polymer sheet", "Materials", "sheet"),
    ("SKU-1012", "Sensor unit", "Electronics", "unit"),
    ("SKU-1013", "Textile roll", "Materials", "roll"),
    ("SKU-1014", "Tooling insert", "Manufacturing", "unit"),
    ("SKU-1015", "Valve assembly", "Equipment", "unit"),
]

WAREHOUSE_DATA = [
    ("WH-DEL", "Delhi warehouse", "Delhi", "India"),
    ("WH-MUM", "Mumbai warehouse", "Mumbai", "India"),
    ("WH-CHN", "Chennai warehouse", "Chennai", "India"),
    ("WH-BLR", "Bengaluru warehouse", "Bengaluru", "India"),
    ("WH-KOL", "Kolkata warehouse", "Kolkata", "India"),
]

PO_STATUS = [
    "delayed",
    "quantity discrepancy",
    "confirmed",
    "in transit",
    "delivered",
    "confirmed",
    "delayed",
    "in transit",
    "confirmed",
    "delivered",
    "confirmed",
    "delayed",
    "in transit",
    "confirmed",
    "delivered",
]

SHIPMENT_STATUS = [
    "delayed",
    "in transit",
    "revised ETA",
    "in transit",
    "delivered",
    "in transit",
    "delayed",
    "in transit",
    "confirmed",
    "delivered",
    "in transit",
    "delayed",
    "in transit",
    "confirmed",
    "delivered",
]


async def seed_demo_data() -> None:
    async with get_session_factory()() as session:
        existing_count = await session.scalar(select(func.count()).select_from(Supplier))
        if existing_count:
            return

        suppliers = [
            Supplier(
                id=supplier_id,
                name=name,
                country=country,
                contact_email=email,
                performance_rating=rating,
            )
            for supplier_id, name, country, email, rating in SUPPLIER_DATA
        ]
        products = [
            Product(product_code=code, name=name, category=category, unit=unit)
            for code, name, category, unit in PRODUCT_DATA
        ]
        warehouses = [
            Warehouse(id=warehouse_id, name=name, city=city, country=country)
            for warehouse_id, name, city, country in WAREHOUSE_DATA
        ]
        session.add_all([*suppliers, *products, *warehouses])
        await session.flush()

        orders: list[PurchaseOrder] = []
        for index in range(15):
            number = index + 1
            orders.append(
                PurchaseOrder(
                    po_number=f"PO-{1000 + number}",
                    supplier_id=SUPPLIER_DATA[index][0],
                    product_id=products[index].id,
                    quantity=100 + number * 10,
                    received_quantity=(0 if PO_STATUS[index] == "delayed" else 80 + number),
                    order_date=date(2025, 1 + (index % 12), 5 + (index % 20)),
                    expected_delivery=date(2025, 2 + (index % 10), 10 + (index % 18)),
                    status=PO_STATUS[index],
                )
            )
        session.add_all(orders)
        await session.flush()

        inventory: list[InventoryRecord] = []
        for index, product in enumerate(products):
            warehouse_index = index // 3
            low_stock = index in {0, 1, 6, 9, 12}
            minimum = 40 + (index % 3) * 10
            inventory.append(
                InventoryRecord(
                    product_id=product.id,
                    warehouse_id=WAREHOUSE_DATA[warehouse_index][0],
                    quantity_on_hand=minimum - 12 if low_stock else minimum + 35,
                    reserved_quantity=5 + index % 8,
                    minimum_stock=minimum,
                )
            )
        session.add_all(inventory)

        shipments = [
            Shipment(
                shipment_number=f"SH-{1000 + index + 1}",
                purchase_order_id=order.id,
                carrier=("NorthLine Freight" if index % 2 == 0 else "Meridian Logistics"),
                status=SHIPMENT_STATUS[index],
                estimated_arrival=date(2025, 3 + (index % 9), 8 + (index % 19)),
            )
            for index, order in enumerate(orders)
        ]
        session.add_all(shipments)
        await session.commit()
