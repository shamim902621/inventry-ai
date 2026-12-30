from datetime import UTC, datetime
from time import time_ns
from uuid import UUID, uuid4

from sqlalchemy import select

from app.db.models import AgentEvent, AgentRun
from app.db.session import get_session_factory


async def create_agent_run(session_id: str, user_query: str) -> UUID:
    run_id = uuid4()
    async with get_session_factory()() as session:
        session.add(
            AgentRun(
                id=run_id,
                conversation_id=UUID(session_id),
                user_query=user_query,
            )
        )
        await session.commit()
    return run_id


async def update_agent_route(
    run_id: str,
    intent: str,
    selected_agents: list[str],
) -> None:
    async with get_session_factory()() as session:
        run = await session.get(AgentRun, UUID(run_id))
        if run is None:
            raise RuntimeError("Agent run not found while saving its route.")
        run.detected_intent = intent
        run.selected_agents = selected_agents
        await session.commit()


async def begin_agent_event(run_id: str, agent_name: str) -> UUID:
    event_id = uuid4()
    async with get_session_factory()() as session:
        run = await session.get(AgentRun, UUID(run_id))
        if run is None:
            raise RuntimeError("Agent run not found while starting an agent.")
        run.current_agent = agent_name
        session.add(
            AgentEvent(
                id=event_id,
                run_id=run.id,
                sequence=time_ns(),
                agent_name=agent_name,
                status="running",
            )
        )
        await session.flush()
        active = await session.scalars(
            select(AgentEvent.agent_name).where(
                AgentEvent.run_id == run.id,
                AgentEvent.status == "running",
            )
        )
        run.current_agent = ", ".join(active.all())
        await session.commit()
    return event_id


async def finish_agent_event(
    event_id: UUID,
    *,
    status: str,
    data_source: str,
    tool_calls: list[dict[str, object]],
    duration_ms: int,
    error_message: str | None = None,
) -> None:
    async with get_session_factory()() as session:
        event = await session.get(AgentEvent, event_id)
        if event is None:
            raise RuntimeError("Agent event not found while completing an agent.")
        event.status = status
        event.data_source = data_source
        event.tool_calls = tool_calls
        event.duration_ms = max(duration_ms, 0)
        event.error_message = error_message
        run = await session.get(AgentRun, event.run_id)
        if run is not None:
            await session.flush()
            active = await session.scalars(
                select(AgentEvent.agent_name).where(
                    AgentEvent.run_id == run.id,
                    AgentEvent.status == "running",
                )
            )
            run.current_agent = ", ".join(active.all()) or None
        await session.commit()


async def finish_agent_run(
    run_id: str,
    *,
    status: str,
    intent: str | None = None,
    selected_agents: list[str] | None = None,
) -> None:
    async with get_session_factory()() as session:
        run = await session.get(AgentRun, UUID(run_id))
        if run is None:
            raise RuntimeError("Agent run not found while finalizing its status.")
        run.status = status
        run.current_agent = None
        run.finished_at = datetime.now(UTC)
        if intent is not None:
            run.detected_intent = intent
        if selected_agents is not None:
            run.selected_agents = selected_agents
        await session.commit()
