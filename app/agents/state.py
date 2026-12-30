import operator
from typing import Annotated, Any, TypedDict


class AgentEventState(TypedDict, total=False):
    agent_name: str
    status: str
    data_source: str
    tool_calls: list[dict[str, Any]]
    duration_ms: int
    error_message: str | None


class AgentState(TypedDict, total=False):
    session_id: str
    run_id: str
    user_query: str
    conversation_history: list[dict[str, str]]
    detected_intent: str
    selected_agents: list[str]
    oracle_data: dict[str, Any]
    asap_data: dict[str, Any]
    inventory_results: dict[str, Any]
    procurement_results: dict[str, Any]
    analysis_results: dict[str, Any]
    final_response: str
    execution_events: Annotated[list[AgentEventState], operator.add]
    execution_errors: Annotated[list[str], operator.add]
