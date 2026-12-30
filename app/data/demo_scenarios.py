import json


DEMO_SCENARIOS = [
    {
        "id": "PO-1001",
        "type": "purchase_order",
        "status": "delayed",
        "supplier": "ABC Motors",
        "reason": "The supplier reported a production issue.",
        "data_label": "Demo data",
    },
    {
        "id": "PO-1002",
        "type": "purchase_order",
        "status": "quantity discrepancy",
        "data_label": "Demo data",
    },
    {
        "id": "Delhi warehouse",
        "type": "inventory",
        "status": "stock shortage",
        "data_label": "Demo data",
    },
    {
        "id": "SH-1003",
        "type": "shipment",
        "status": "revised ETA",
        "data_label": "Demo data",
    },
]


def demo_context() -> str:
    return json.dumps(DEMO_SCENARIOS, ensure_ascii=False)
