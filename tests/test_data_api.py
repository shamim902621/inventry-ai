import httpx

from app.main import app
from conftest import run_with_database


def test_seeded_data_counts_and_crud_for_oracle_and_asap(with_database) -> None:
    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            suppliers = await client.get("/api/v1/oracle/suppliers")
            products = await client.get("/api/v1/oracle/products")
            orders = await client.get("/api/v1/oracle/purchase-orders")
            warehouses = await client.get("/api/v1/asap/warehouses")
            inventory = await client.get("/api/v1/asap/inventory")
            shipments = await client.get("/api/v1/asap/shipments")

            supplier = await client.post(
                "/api/v1/oracle/suppliers",
                json={
                    "id": "SUP-TEST",
                    "name": "Test Supplier",
                    "country": "India",
                    "contact_email": "test@example.com",
                    "performance_rating": 4.2,
                },
            )
            supplier_update = await client.put(
                "/api/v1/oracle/suppliers/SUP-TEST",
                json={
                    "name": "Updated Test Supplier",
                    "country": "India",
                    "contact_email": "updated@example.com",
                    "performance_rating": 4.4,
                },
            )
            product = await client.post(
                "/api/v1/oracle/products",
                json={
                    "product_code": "SKU-TEST",
                    "name": "Test component",
                    "category": "Testing",
                    "unit": "unit",
                },
            )
            product_id = product.json()["id"]
            product_update = await client.put(
                f"/api/v1/oracle/products/{product_id}",
                json={
                    "product_code": "SKU-TEST",
                    "name": "Updated test component",
                    "category": "Testing",
                    "unit": "unit",
                },
            )
            warehouse = await client.post(
                "/api/v1/asap/warehouses",
                json={
                    "id": "WH-TEST",
                    "name": "Test warehouse",
                    "city": "Pune",
                    "country": "India",
                },
            )
            warehouse_update = await client.put(
                "/api/v1/asap/warehouses/WH-TEST",
                json={
                    "name": "Updated test warehouse",
                    "city": "Pune",
                    "country": "India",
                },
            )
            order = await client.post(
                "/api/v1/oracle/purchase-orders",
                json={
                    "po_number": "PO-TEST",
                    "supplier_id": "SUP-TEST",
                    "product_id": product_id,
                    "quantity": 20,
                    "received_quantity": 5,
                    "order_date": "2026-01-05",
                    "expected_delivery": "2026-02-05",
                    "status": "confirmed",
                },
            )
            order_id = order.json()["id"]
            order_update = await client.put(
                f"/api/v1/oracle/purchase-orders/{order_id}",
                json={
                    "po_number": "PO-TEST",
                    "supplier_id": "SUP-TEST",
                    "product_id": product_id,
                    "quantity": 20,
                    "received_quantity": 10,
                    "order_date": "2026-01-05",
                    "expected_delivery": "2026-02-05",
                    "status": "in transit",
                },
            )
            record = await client.post(
                "/api/v1/asap/inventory",
                json={
                    "product_id": product_id,
                    "warehouse_id": "WH-TEST",
                    "quantity_on_hand": 15,
                    "reserved_quantity": 2,
                    "minimum_stock": 10,
                },
            )
            record_id = record.json()["id"]
            record_update = await client.put(
                f"/api/v1/asap/inventory/{record_id}",
                json={
                    "product_id": product_id,
                    "warehouse_id": "WH-TEST",
                    "quantity_on_hand": 18,
                    "reserved_quantity": 3,
                    "minimum_stock": 12,
                },
            )
            shipment = await client.post(
                "/api/v1/asap/shipments",
                json={
                    "shipment_number": "SH-TEST",
                    "purchase_order_id": order_id,
                    "carrier": "Test carrier",
                    "status": "in transit",
                    "estimated_arrival": "2026-02-10",
                },
            )
            shipment_id = shipment.json()["id"]
            shipment_update = await client.put(
                f"/api/v1/asap/shipments/{shipment_id}",
                json={
                    "shipment_number": "SH-TEST",
                    "purchase_order_id": order_id,
                    "carrier": "Updated test carrier",
                    "status": "delayed",
                    "estimated_arrival": "2026-02-12",
                },
            )

            deleted_inventory = await client.delete(f"/api/v1/asap/inventory/{record_id}")
            deleted_shipment = await client.delete(f"/api/v1/asap/shipments/{shipment_id}")
            deleted_order = await client.delete(f"/api/v1/oracle/purchase-orders/{order_id}")
            deleted_product = await client.delete(f"/api/v1/oracle/products/{product_id}")
            deleted_supplier = await client.delete("/api/v1/oracle/suppliers/SUP-TEST")
            deleted_warehouse = await client.delete("/api/v1/asap/warehouses/WH-TEST")

            agents = await client.get("/api/v1/agents/definitions")

        assert [response.status_code for response in (
            suppliers,
            products,
            orders,
            warehouses,
            inventory,
            shipments,
        )] == [200] * 6
        assert len(suppliers.json()) == 15
        assert len(products.json()) == 15
        assert len(orders.json()) == 15
        assert len(inventory.json()) == 15
        assert len(shipments.json()) == 15
        assert len(warehouses.json()) == 5
        assert supplier.status_code == 201
        assert supplier_update.status_code == 200
        assert supplier_update.json()["name"] == "Updated Test Supplier"
        assert product.status_code == 201
        assert product_update.status_code == 200
        assert warehouse.status_code == 201
        assert warehouse_update.status_code == 200
        assert order.status_code == 201
        assert order_update.status_code == 200
        assert record.status_code == 201
        assert record_update.status_code == 200
        assert shipment.status_code == 201
        assert shipment_update.status_code == 200
        assert all(response.status_code == 200 for response in (
            deleted_inventory,
            deleted_shipment,
            deleted_order,
            deleted_product,
            deleted_supplier,
            deleted_warehouse,
        ))
        assert len(agents.json()) == 6

    run_with_database(with_database, exercise)


def test_api_rejects_bad_relationship_and_overflow_quantities(with_database) -> None:
    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            bad_quantity = await client.post(
                "/api/v1/oracle/purchase-orders",
                json={
                    "po_number": "PO-BAD",
                    "supplier_id": "SUP-1001",
                    "product_id": "00000000-0000-0000-0000-000000000001",
                    "quantity": 3,
                    "received_quantity": 4,
                    "order_date": "2026-01-01",
                    "expected_delivery": "2026-02-01",
                    "status": "confirmed",
                },
            )
            bad_relation = await client.post(
                "/api/v1/oracle/purchase-orders",
                json={
                    "po_number": "PO-REL",
                    "supplier_id": "SUP-MISSING",
                    "product_id": "00000000-0000-0000-0000-000000000001",
                    "quantity": 3,
                    "received_quantity": 1,
                    "order_date": "2026-01-01",
                    "expected_delivery": "2026-02-01",
                    "status": "confirmed",
                },
            )
        assert bad_quantity.status_code == 422
        assert bad_relation.status_code == 409

    run_with_database(with_database, exercise)
