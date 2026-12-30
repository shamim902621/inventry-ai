import json

import httpx
from sqlalchemy import BigInteger

from app.agents.execution_store import begin_agent_event, create_agent_run
from app.agents import workflow
from app.db.models import AgentEvent, Conversation
from app.db.session import get_session_factory
from app.main import app
from conftest import run_with_database


TEST_QUESTIONS = [
    ("Show all low-stock products in Delhi.", {"inventory"}),
    ("Which purchase orders are delayed?", {"procurement"}),
    ("Which suppliers have delayed deliveries?", {"procurement"}),
    ("Show inventory across all warehouses.", {"inventory"}),
    (
        "Which low-stock products have delayed purchase orders?",
        {"inventory", "procurement", "analysis"},
    ),
    ("What products need immediate replenishment?", {"inventory"}),
    (
        "Compare Oracle purchase orders with ASAP inventory",
        {"inventory", "procurement", "analysis"},
    ),
    ("Give me a supply-chain risk summary.", {"inventory", "procurement", "analysis"}),
    ("Show delayed shipments.", {"procurement"}),
    ("Which suppliers should we follow up with?", {"procurement"}),
]


def _selected_agents(query: str) -> list[str]:
    lowered = query.casefold()
    asks_inventory = any(
        term in lowered
        for term in ("inventory", "stock", "warehouse", "replenishment", "replenish")
    )
    asks_procurement = any(
        term in lowered
        for term in ("purchase order", "supplier", "delivery", "shipment", "delayed", "po ")
    )
    asks_analysis = any(
        term in lowered
        for term in ("compare", "risk", "summary")
    ) or (asks_inventory and asks_procurement)
    if asks_analysis:
        return ["inventory", "procurement", "analysis"]
    if asks_inventory:
        return ["inventory"]
    if asks_procurement:
        return ["procurement"]
    return []


async def fake_agent_completion(
    system_prompt: str,
    user_content: str,
    *,
    json_output: bool = False,
) -> str:
    if "Orchestrator Agent" in system_prompt:
        context = json.loads(user_content)
        query = context["current_query"]
        selected = _selected_agents(query)
        if "analysis" in selected:
            intent = "supply_chain_risk"
        elif selected:
            intent = selected[0]
        else:
            intent = "general"
        return json.dumps({"intent": intent, "agents": selected})
    if "Data Agent" in system_prompt:
        context = json.loads(user_content)
        query = context["query"].casefold()
        return json.dumps({
            "warehouse": "Delhi" if "delhi" in query else None,
            "po_number": None,
            "purchase_order_status": "delayed" if "delayed" in query else None,
            "shipment_status": "delayed" if "delayed" in query else None,
        })
    if "Response Agent" in system_prompt:
        return "Answer based on the verified database records."
    return "Specialist summary based only on the supplied records."


def test_ten_demo_queries_route_only_required_agents_and_use_seeded_data(
    with_database,
    monkeypatch,
) -> None:
    monkeypatch.setattr(workflow, "generate_agent_completion", fake_agent_completion)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            for question, _expected_specialists in TEST_QUESTIONS:
                created = await client.post("/api/v1/conversations")
                response = await client.post(
                    "/api/v1/chat",
                    json={
                        "session_id": created.json()["session_id"],
                        "message": question,
                        "voice_enabled": False,
                    },
                )
                assert response.status_code == 200, (question, response.text)

            response = await client.get("/api/v1/agents/runs?limit=20")

        assert response.status_code == 200
        runs = response.json()
        assert len(runs) == len(TEST_QUESTIONS)
        by_query = {run["user_query"]: run for run in runs}
        for question, expected_specialists in TEST_QUESTIONS:
            run = by_query[question]
            actual_specialists = set(run["selected_agents"]) & {
                "inventory",
                "procurement",
                "analysis",
            }
            assert actual_specialists == expected_specialists, question
            executed = {event["agent_name"] for event in run["events"]}
            assert "orchestrator" in executed
            assert "data" in executed
            assert "response" in executed
            assert actual_specialists.issubset(executed)
            assert run["status"] == "completed"
            assert all(event["status"] == "completed" for event in run["events"])

        low_stock = by_query[TEST_QUESTIONS[0][0]]
        low_stock_event = next(event for event in low_stock["events"] if event["agent_name"] == "inventory")
        low_stock_tool = next(call for call in low_stock_event["tool_calls"] if call["tool"] == "get_low_stock_products")
        assert low_stock_tool["records"] == 2

        delayed_pos = by_query[TEST_QUESTIONS[1][0]]
        procurement_event = next(event for event in delayed_pos["events"] if event["agent_name"] == "procurement")
        delayed_tool = next(call for call in procurement_event["tool_calls"] if call["tool"] == "get_delayed_purchase_orders")
        assert delayed_tool["records"] == 3

        all_warehouses = by_query[TEST_QUESTIONS[3][0]]
        inventory_event = next(event for event in all_warehouses["events"] if event["agent_name"] == "inventory")
        inventory_tool = next(call for call in inventory_event["tool_calls"] if call["tool"] == "get_warehouse_inventory")
        assert inventory_tool["records"] == 15

    run_with_database(with_database, exercise)


def test_agent_event_sequence_persists_nanosecond_timestamp(with_database) -> None:
    async def exercise() -> None:
        assert isinstance(AgentEvent.__table__.c.sequence.type, BigInteger)

        async with get_session_factory()() as session:
            conversation = Conversation()
            session.add(conversation)
            await session.commit()
            session_id = str(conversation.id)

        run_id = await create_agent_run(session_id, "test event sequence")
        event_id = await begin_agent_event(str(run_id), "orchestrator")

        async with get_session_factory()() as session:
            event = await session.get(AgentEvent, event_id)
            assert event is not None
            assert event.sequence > 2**31 - 1

    run_with_database(with_database, exercise)
