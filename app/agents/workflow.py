import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.execution_store import (
    begin_agent_event,
    finish_agent_event,
    finish_agent_run,
    update_agent_route,
)
from app.agents.state import AgentState
from app.agents.tools.data import (
    get_asap_inventory,
    get_asap_shipments,
    get_oracle_products,
    get_oracle_suppliers,
    get_product_details,
    get_purchase_orders,
)
from app.agents.tools.inventory import (
    get_low_stock_products,
    get_reorder_recommendations,
    get_warehouse_inventory_records,
)
from app.agents.tools.procurement import (
    get_delayed_purchase_orders,
    get_purchase_order_details,
    get_shipment_status,
    get_supplier_performance,
)
from app.ai.groq_service import AIProviderError, generate_agent_completion


logger = logging.getLogger(__name__)
_AGENT_DATA_LIMIT = 20

ORCHESTRATOR_PROMPT = """You are Jonah's Orchestrator Agent.
Classify the request and choose only necessary specialist agents. Return a JSON object:
{"intent":"short_snake_case","agents":["inventory","procurement","analysis"]}.
Allowed agents: inventory, procurement, analysis. Do not select response or data; they
are workflow stages. Select inventory for stock/warehouse/replenishment questions.
Select procurement for purchase orders, suppliers, delivery or shipment questions.
Select both inventory and procurement plus analysis for cross-domain comparisons or
supply-chain risk reports. Do not select every agent by default. For unrelated/general
questions, return an empty agents array. Use recent conversation context for follow-ups.
"""

DATA_PROMPT = """You are the Data Agent. Create a safe retrieval plan, not SQL.
Return JSON only with these optional filters:
{"warehouse":null,"po_number":null,"purchase_order_status":null,"shipment_status":null}.
Use only a warehouse/city name stated by the user, a PO-#### identifier, or a status
explicitly requested by the user. Valid purchase-order statuses are delayed, quantity
discrepancy, confirmed, in transit, delivered. Valid shipment statuses are delayed,
revised ETA, in transit, confirmed, delivered. Never produce SQL or invent filters.
"""

INVENTORY_PROMPT = """You are the Inventory Agent. Analyze only the supplied PostgreSQL
ASAP inventory tool results. Explain low stock, available versus minimum quantity,
shortage counts, and reorder quantities only when present. Do not invent counts,
products, warehouses, or thresholds. Identify these as demo records.
"""

PROCUREMENT_PROMPT = """You are the Procurement Agent. Analyze only the supplied
PostgreSQL Oracle purchase-order and ASAP shipment tool results. Report exact PO,
supplier, product, quantities, status, carrier, and ETA only when present. Do not
invent delivery dates or supplier facts. Identify these as demo records.
"""

ANALYSIS_PROMPT = """You are the Analysis Agent. Combine the supplied inventory and
procurement findings. Prioritize cross-domain shortages and delayed orders using only
the provided records. State when records cannot be matched or a metric is unavailable.
Do not invent business values. Make recommendations traceable to the supplied data.
"""

RESPONSE_PROMPT = """You are Jonah AI's Response Agent. Answer the user's question
clearly and concisely using only verified PostgreSQL records and the specialist results.
Never invent product names, quantities, PO numbers, supplier facts, shipment states,
dates, or metrics. Mark records as demo data. If a requested fact is missing, say it is
not available in the connected demo records. Give practical next steps only when they
follow from supplied evidence. Format for readable chat and speech.
"""

_VALID_PO_STATUSES = {
    "delayed",
    "quantity discrepancy",
    "confirmed",
    "in transit",
    "delivered",
}
_VALID_SHIPMENT_STATUSES = {
    "delayed",
    "revised eta",
    "in transit",
    "confirmed",
    "delivered",
}
_PO_NUMBER_PATTERN = re.compile(r"^PO-\d{4,8}$", re.IGNORECASE)


def _fallback_route(query: str) -> tuple[str, list[str]]:
    lowered = query.casefold()
    inventory_terms = ("inventory", "stock", "warehouse", "replenish", "reorder", "shortage")
    procurement_terms = (
        "purchase order",
        "purchase orders",
        "supplier",
        "shipment",
        "delivery",
        "delayed",
        "po-",
    )
    wants_inventory = any(term in lowered for term in inventory_terms)
    wants_procurement = any(term in lowered for term in procurement_terms)
    wants_analysis = any(
        term in lowered
        for term in ("risk", "compare", "comparison", "across", "complete", "summary")
    )
    if wants_analysis or (wants_inventory and wants_procurement):
        return "supply_chain_risk", ["inventory", "procurement", "analysis"]
    if wants_inventory:
        return "inventory", ["inventory"]
    if wants_procurement:
        return "procurement", ["procurement"]
    return "general", []


def _validate_route(raw: str, query: str) -> tuple[str, list[str]]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return _fallback_route(query)
    if not isinstance(value, dict):
        return _fallback_route(query)

    intent = value.get("intent")
    selected = value.get("agents")
    if not isinstance(intent, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", intent):
        fallback_intent, fallback_agents = _fallback_route(query)
        if not isinstance(selected, list):
            return fallback_intent, fallback_agents
        intent = fallback_intent
    if not isinstance(selected, list):
        return _fallback_route(query)
    selected_agents = list(dict.fromkeys(
        agent for agent in selected
        if isinstance(agent, str) and agent in {"inventory", "procurement", "analysis"}
    ))
    if "analysis" in selected_agents or {"inventory", "procurement"}.issubset(selected_agents):
        selected_agents = ["inventory", "procurement", "analysis"]
    return intent, selected_agents


def _validate_data_plan(raw: str, query: str) -> dict[str, str | None]:
    empty_plan: dict[str, str | None] = {
        "warehouse": None,
        "po_number": None,
        "purchase_order_status": None,
        "shipment_status": None,
    }
    try:
        plan = json.loads(raw)
    except json.JSONDecodeError:
        plan = {}
    if not isinstance(plan, dict):
        plan = {}

    warehouse = plan.get("warehouse")
    if isinstance(warehouse, str) and 1 <= len(warehouse.strip()) <= 80:
        empty_plan["warehouse"] = warehouse.strip()

    po_number = plan.get("po_number")
    if isinstance(po_number, str) and _PO_NUMBER_PATTERN.fullmatch(po_number.strip()):
        empty_plan["po_number"] = po_number.strip().upper()

    po_status = plan.get("purchase_order_status")
    if isinstance(po_status, str) and po_status.casefold() in _VALID_PO_STATUSES:
        empty_plan["purchase_order_status"] = po_status.casefold()

    shipment_status = plan.get("shipment_status")
    if isinstance(shipment_status, str) and shipment_status.casefold() in _VALID_SHIPMENT_STATUSES:
        empty_plan["shipment_status"] = shipment_status.casefold()

    query_lower = query.casefold()
    if empty_plan["warehouse"] is None:
        for city in ("delhi", "mumbai", "chennai", "bengaluru", "kolkata"):
            if city in query_lower:
                empty_plan["warehouse"] = city
                break
    if empty_plan["po_number"] is None:
        match = _PO_NUMBER_PATTERN.search(query)
        if match:
            empty_plan["po_number"] = match.group().upper()
    if empty_plan["purchase_order_status"] is None and "delayed" in query_lower:
        empty_plan["purchase_order_status"] = "delayed"
    if empty_plan["shipment_status"] is None and "delayed" in query_lower:
        empty_plan["shipment_status"] = "delayed"
    return empty_plan


async def _record_node(
    state: AgentState,
    agent_name: str,
    data_source: str,
    operation: Callable[[], Awaitable[tuple[dict[str, Any], list[dict[str, object]]]]],
    *,
    continue_on_error: bool = False,
    failure_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    event_id = await begin_agent_event(state["run_id"], agent_name)
    started = time.perf_counter()
    try:
        updates, tool_calls = await operation()
    except Exception as exc:
        error_message = (
            str(exc)
            if isinstance(exc, AIProviderError)
            else f"{agent_name} failed ({type(exc).__name__})."
        )
        logger.error(
            "Agent execution failed agent=%s run_id=%s error_type=%s",
            agent_name,
            state["run_id"],
            type(exc).__name__,
        )
        await finish_agent_event(
            event_id,
            status="failed",
            data_source=data_source,
            tool_calls=[],
            duration_ms=int((time.perf_counter() - started) * 1000),
            error_message=error_message,
        )
        if continue_on_error:
            return {
                **(failure_result or {}),
                "execution_errors": [error_message],
                "execution_events": [
                    {
                        "agent_name": agent_name,
                        "status": "failed",
                        "data_source": data_source,
                        "tool_calls": [],
                        "duration_ms": int((time.perf_counter() - started) * 1000),
                        "error_message": error_message,
                    }
                ],
            }
        raise

    duration_ms = int((time.perf_counter() - started) * 1000)
    await finish_agent_event(
        event_id,
        status="completed",
        data_source=data_source,
        tool_calls=tool_calls,
        duration_ms=duration_ms,
    )
    updates["execution_events"] = [
        {
            "agent_name": agent_name,
            "status": "completed",
            "data_source": data_source,
            "tool_calls": tool_calls,
            "duration_ms": duration_ms,
            "error_message": None,
        }
    ]
    return updates


async def orchestrator_agent(state: AgentState) -> dict[str, Any]:
    async def operation() -> tuple[dict[str, Any], list[dict[str, object]]]:
        context = {
            "recent_conversation": state.get("conversation_history", [])[-8:],
            "current_query": state["user_query"],
        }
        raw = await generate_agent_completion(
            ORCHESTRATOR_PROMPT,
            json.dumps(context, ensure_ascii=False, default=str),
            json_output=True,
        )
        intent, specialists = _validate_route(raw, state["user_query"])
        selected = ["orchestrator", "data", *specialists, "response"]
        await update_agent_route(state["run_id"], intent, selected)
        return {
            "detected_intent": intent,
            "selected_agents": selected,
        }, [{"tool": "classify_intent", "data_source": "Groq", "records": 0}]

    return await _record_node(state, "orchestrator", "Groq", operation)


async def data_agent(state: AgentState) -> dict[str, Any]:
    async def operation() -> tuple[dict[str, Any], list[dict[str, object]]]:
        specialist_names = [
            agent for agent in ("inventory", "procurement")
            if agent in state.get("selected_agents", [])
        ]
        raw_plan = await generate_agent_completion(
            DATA_PROMPT,
            json.dumps(
                {
                    "query": state["user_query"],
                    "specialists": specialist_names,
                    "recent_context": state.get("conversation_history", [])[-4:],
                },
                ensure_ascii=False,
                default=str,
            ),
            json_output=True,
        )
        plan = _validate_data_plan(raw_plan, state["user_query"])
        oracle_data: dict[str, Any] = {}
        asap_data: dict[str, Any] = {}
        tool_calls: list[dict[str, object]] = []
        query = state["user_query"].casefold()

        if "inventory" in specialist_names:
            inventory = await get_asap_inventory(
                warehouse=plan["warehouse"],
                limit=_AGENT_DATA_LIMIT,
            )
            asap_data["inventory"] = inventory
            products = await get_oracle_products(limit=_AGENT_DATA_LIMIT)
            oracle_data["products"] = products
            tool_calls.append({
                "tool": "get_asap_inventory",
                "data_source": "ASAP PostgreSQL",
                "records": len(inventory),
            })
            tool_calls.append({
                "tool": "get_oracle_products",
                "data_source": "Oracle PostgreSQL",
                "records": len(products),
            })

        if "procurement" in specialist_names:
            status = plan["purchase_order_status"]
            orders = await get_purchase_orders(
                status=status,
                po_number=plan["po_number"],
                limit=_AGENT_DATA_LIMIT,
            )
            oracle_data["purchase_orders"] = orders
            tool_calls.append({
                "tool": "get_purchase_orders",
                "data_source": "Oracle PostgreSQL",
                "records": len(orders),
            })
            if any(term in query for term in ("supplier", "performance", "follow up", "follow-up")):
                suppliers = await get_oracle_suppliers(limit=_AGENT_DATA_LIMIT)
                oracle_data["suppliers"] = suppliers
                tool_calls.append({
                    "tool": "get_oracle_suppliers",
                    "data_source": "Oracle PostgreSQL",
                    "records": len(suppliers),
                })
            if any(term in query for term in ("shipment", "delivery", "arrive", "eta")):
                shipments = await get_asap_shipments(
                    status=plan["shipment_status"],
                    limit=_AGENT_DATA_LIMIT,
                )
                asap_data["shipments"] = shipments
                tool_calls.append({
                    "tool": "get_asap_shipments",
                    "data_source": "ASAP PostgreSQL",
                    "records": len(shipments),
                })
            if plan["po_number"]:
                products = await get_product_details(
                    next(
                        (
                            str(order["product_code"])
                            for order in orders
                            if order["po_number"] == plan["po_number"]
                        ),
                        "",
                    )
                ) if orders else []
                if products:
                    oracle_data["products"] = products
                    tool_calls.append({
                        "tool": "get_product_details",
                        "data_source": "Oracle PostgreSQL",
                        "records": len(products),
                    })
        elif "product" in query and "inventory" not in specialist_names:
            products = await get_oracle_products(limit=_AGENT_DATA_LIMIT)
            oracle_data["products"] = products
            tool_calls.append({
                "tool": "get_oracle_products",
                "data_source": "Oracle PostgreSQL",
                "records": len(products),
            })

        tool_calls.insert(0, {
            "tool": "build_retrieval_plan",
            "data_source": "Groq",
            "records": 0,
        })
        return {
            "oracle_data": oracle_data,
            "asap_data": asap_data,
        }, tool_calls

    return await _record_node(state, "data", "Groq + relevant PostgreSQL datasets", operation)


def _warehouse_for_query(state: AgentState) -> str | None:
    query = state["user_query"].casefold()
    for record in state.get("asap_data", {}).get("inventory", []):
        for field in ("city", "warehouse"):
            value = record.get(field)
            if isinstance(value, str) and value.casefold() in query:
                return value
    return None


async def inventory_agent(state: AgentState) -> dict[str, Any]:
    async def operation() -> tuple[dict[str, Any], list[dict[str, object]]]:
        query = state["user_query"].casefold()
        warehouse = _warehouse_for_query(state)
        tool_calls: list[dict[str, object]] = []
        results: dict[str, Any] = {}
        if any(term in query for term in ("reorder", "replenish", "immediate")):
            rows = await get_reorder_recommendations(
                warehouse,
                limit=_AGENT_DATA_LIMIT,
            )
            results["reorder_recommendations"] = rows
            tool_calls.append({
                "tool": "get_reorder_recommendations",
                "data_source": "ASAP PostgreSQL",
                "records": len(rows),
            })
        elif any(term in query for term in ("low stock", "low-stock", "shortage", "risk")):
            rows = await get_low_stock_products(
                warehouse,
                limit=_AGENT_DATA_LIMIT,
            )
            results["low_stock_products"] = rows
            tool_calls.append({
                "tool": "get_low_stock_products",
                "data_source": "ASAP PostgreSQL",
                "records": len(rows),
            })
        else:
            rows = await get_warehouse_inventory_records(
                warehouse,
                limit=_AGENT_DATA_LIMIT,
            )
            results["warehouse_inventory"] = rows
            tool_calls.append({
                "tool": "get_warehouse_inventory",
                "data_source": "ASAP PostgreSQL",
                "records": len(rows),
            })

        analysis = await generate_agent_completion(
            INVENTORY_PROMPT,
            json.dumps(
                {"query": state["user_query"], "tool_results": results},
                ensure_ascii=False,
                default=str,
            ),
        )
        results["specialist_summary"] = analysis
        return {"inventory_results": results}, tool_calls

    return await _record_node(
        state,
        "inventory",
        "ASAP PostgreSQL + Groq",
        operation,
        continue_on_error=True,
        failure_result={"inventory_results": {}},
    )


async def procurement_agent(state: AgentState) -> dict[str, Any]:
    async def operation() -> tuple[dict[str, Any], list[dict[str, object]]]:
        query = state["user_query"].casefold()
        results: dict[str, Any] = {}
        tool_calls: list[dict[str, object]] = []
        po_match = _PO_NUMBER_PATTERN.search(state["user_query"])

        if po_match:
            orders = await get_purchase_order_details(po_match.group())
            results["purchase_order_details"] = orders
            tool_calls.append({
                "tool": "get_purchase_order_details",
                "data_source": "Oracle PostgreSQL",
                "records": len(orders),
            })
        elif any(term in query for term in ("shipment", "delivery", "eta")):
            status = "delayed" if "delayed" in query else None
            shipments = await get_shipment_status(
                status=status,
                limit=_AGENT_DATA_LIMIT,
            )
            results["shipments"] = shipments
            tool_calls.append({
                "tool": "get_shipment_status",
                "data_source": "ASAP PostgreSQL",
                "records": len(shipments),
            })
        elif any(term in query for term in ("delayed", "late", "follow up", "follow-up", "risk")):
            orders = await get_delayed_purchase_orders(limit=_AGENT_DATA_LIMIT)
            results["delayed_purchase_orders"] = orders
            tool_calls.append({
                "tool": "get_delayed_purchase_orders",
                "data_source": "Oracle PostgreSQL",
                "records": len(orders),
            })
        else:
            orders = await get_purchase_orders(limit=_AGENT_DATA_LIMIT)
            results["purchase_orders"] = orders
            tool_calls.append({
                "tool": "get_purchase_orders",
                "data_source": "Oracle PostgreSQL",
                "records": len(orders),
            })

        if any(term in query for term in ("supplier", "follow up", "follow-up", "performance")):
            suppliers = await get_supplier_performance(limit=_AGENT_DATA_LIMIT)
            results["supplier_performance"] = suppliers
            tool_calls.append({
                "tool": "get_supplier_performance",
                "data_source": "Oracle PostgreSQL",
                "records": len(suppliers),
            })

        summary = await generate_agent_completion(
            PROCUREMENT_PROMPT,
            json.dumps(
                {"query": state["user_query"], "tool_results": results},
                ensure_ascii=False,
                default=str,
            ),
        )
        results["specialist_summary"] = summary
        return {"procurement_results": results}, tool_calls

    return await _record_node(
        state,
        "procurement",
        "Oracle PostgreSQL + ASAP PostgreSQL + Groq",
        operation,
        continue_on_error=True,
        failure_result={"procurement_results": {}},
    )


async def analysis_agent(state: AgentState) -> dict[str, Any]:
    async def operation() -> tuple[dict[str, Any], list[dict[str, object]]]:
        inventory_rows = (
            state.get("inventory_results", {}).get("low_stock_products")
            or state.get("inventory_results", {}).get("reorder_recommendations")
            or []
        )
        delayed_orders = state.get("procurement_results", {}).get("delayed_purchase_orders", [])
        delayed_products = {
            str(order.get("product_code"))
            for order in delayed_orders
            if order.get("product_code")
        }
        linked_risks = [
            {
                "product_code": row.get("product_code"),
                "product_name": row.get("product_name"),
                "warehouse": row.get("warehouse"),
                "shortage_quantity": row.get("shortage_quantity"),
                "delayed_purchase_order": row.get("product_code") in delayed_products,
            }
            for row in inventory_rows
        ]
        analysis_input = {
            "inventory_results": state.get("inventory_results", {}),
            "procurement_results": state.get("procurement_results", {}),
            "cross_domain_shortage_matches": linked_risks,
        }
        summary = await generate_agent_completion(
            ANALYSIS_PROMPT,
            json.dumps(analysis_input, ensure_ascii=False, default=str),
        )
        return {
            "analysis_results": {
                "cross_domain_shortage_matches": linked_risks,
                "summary": summary,
            },
        }, [{
            "tool": "cross_domain_risk_analysis",
            "data_source": "Verified Oracle and ASAP PostgreSQL results",
            "records": len(linked_risks),
        }]

    return await _record_node(
        state,
        "analysis",
        "Oracle PostgreSQL + ASAP PostgreSQL + Groq",
        operation,
        continue_on_error=True,
        failure_result={"analysis_results": {}},
    )


async def response_agent(state: AgentState) -> dict[str, Any]:
    async def operation() -> tuple[dict[str, Any], list[dict[str, object]]]:
        evidence = {
            "intent": state.get("detected_intent", "general"),
            "verified_oracle_records": state.get("oracle_data", {}),
            "verified_asap_records": state.get("asap_data", {}),
            "inventory_agent": state.get("inventory_results", {}),
            "procurement_agent": state.get("procurement_results", {}),
            "analysis_agent": state.get("analysis_results", {}),
            "execution_errors": state.get("execution_errors", []),
        }
        user_content = json.dumps(
            {
                "recent_conversation": state.get("conversation_history", [])[-8:],
                "current_question": state["user_query"],
                "verified_evidence": evidence,
            },
            ensure_ascii=False,
            default=str,
        )
        answer = await generate_agent_completion(RESPONSE_PROMPT, user_content)
        return {"final_response": answer}, [{
            "tool": "grounded_response_generation",
            "data_source": "Groq using verified PostgreSQL records",
            "records": sum(
                len(records)
                for data_set in (state.get("oracle_data", {}), state.get("asap_data", {}))
                for records in data_set.values()
                if isinstance(records, list)
            ),
        }]

    return await _record_node(state, "response", "Groq + verified PostgreSQL records", operation)


def _route_specialists(state: AgentState) -> list[str]:
    selected = state.get("selected_agents", [])
    targets = [
        f"{agent}_agent"
        for agent in ("inventory", "procurement")
        if agent in selected
    ]
    return targets or ["response_agent"]


def _route_after_specialist(state: AgentState) -> str:
    return "analysis_agent" if "analysis" in state.get("selected_agents", []) else "response_agent"


def build_workflow():
    builder = StateGraph(AgentState)
    builder.add_node("orchestrator_agent", orchestrator_agent)
    builder.add_node("data_agent", data_agent)
    builder.add_node("inventory_agent", inventory_agent)
    builder.add_node("procurement_agent", procurement_agent)
    builder.add_node("analysis_agent", analysis_agent)
    builder.add_node("response_agent", response_agent)

    builder.add_edge(START, "orchestrator_agent")
    builder.add_edge("orchestrator_agent", "data_agent")
    builder.add_conditional_edges(
        "data_agent",
        _route_specialists,
        {
            "inventory_agent": "inventory_agent",
            "procurement_agent": "procurement_agent",
            "response_agent": "response_agent",
        },
    )
    builder.add_conditional_edges(
        "inventory_agent",
        _route_after_specialist,
        {
            "analysis_agent": "analysis_agent",
            "response_agent": "response_agent",
        },
    )
    builder.add_conditional_edges(
        "procurement_agent",
        _route_after_specialist,
        {
            "analysis_agent": "analysis_agent",
            "response_agent": "response_agent",
        },
    )
    builder.add_edge("analysis_agent", "response_agent")
    builder.add_edge("response_agent", END)
    return builder.compile()


async def run_supply_chain_workflow(
    *,
    session_id: str,
    run_id: str,
    user_query: str,
    conversation_history: list[dict[str, str]],
) -> str:
    graph = build_workflow()
    try:
        result = await graph.ainvoke(
            {
                "session_id": session_id,
                "run_id": run_id,
                "user_query": user_query,
                "conversation_history": conversation_history,
                "oracle_data": {},
                "asap_data": {},
                "inventory_results": {},
                "procurement_results": {},
                "analysis_results": {},
                "execution_events": [],
                "execution_errors": [],
            }
        )
    except Exception:
        await finish_agent_run(run_id, status="failed")
        raise
    answer = result.get("final_response")
    if not isinstance(answer, str) or not answer.strip():
        await finish_agent_run(run_id, status="failed")
        raise AIProviderError("The response agent returned an empty answer.")
    await finish_agent_run(
        run_id,
        status="completed",
        intent=result.get("detected_intent"),
        selected_agents=result.get("selected_agents"),
    )
    return answer.strip()
