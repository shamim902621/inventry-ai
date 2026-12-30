from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import MAX_DATA_RECORDS
from app.db.models import AgentRun
from app.db.session import get_db
from app.schemas.data import AgentRunResponse


router = APIRouter(prefix="/agents", tags=["AI Agents"])

AGENT_DEFINITIONS = [
    {"name": "orchestrator", "title": "Orchestrator Agent", "responsibility": "Classifies questions and routes only required specialists."},
    {"name": "data", "title": "Data Agent", "responsibility": "Creates a constrained data retrieval plan and fetches PostgreSQL records."},
    {"name": "inventory", "title": "Inventory Agent", "responsibility": "Analyzes ASAP warehouse stock, shortages, and reorder needs."},
    {"name": "procurement", "title": "Procurement Agent", "responsibility": "Analyzes Oracle purchase orders, suppliers, and ASAP shipments."},
    {"name": "analysis", "title": "Analysis Agent", "responsibility": "Connects inventory and procurement findings into supply-chain risks."},
    {"name": "response", "title": "Response Agent", "responsibility": "Generates a grounded response from verified records and agent findings."},
]


def _serialize_run(run: AgentRun) -> dict[str, object]:
    finish = run.finished_at or datetime.now(UTC)
    return {
        "id": run.id,
        "session_id": run.conversation_id,
        "user_query": run.user_query,
        "detected_intent": run.detected_intent,
        "selected_agents": run.selected_agents,
        "status": run.status,
        "current_agent": run.current_agent,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duration_ms": max(int((finish - run.started_at).total_seconds() * 1000), 0),
        "events": [
            {
                "agent_name": event.agent_name,
                "status": event.status,
                "data_source": event.data_source,
                "tool_calls": event.tool_calls,
                "duration_ms": event.duration_ms,
                "error_message": event.error_message,
            }
            for event in run.events
        ],
    }


@router.get("/definitions")
async def list_agent_definitions() -> list[dict[str, str]]:
    return AGENT_DEFINITIONS


@router.get("/runs", response_model=list[AgentRunResponse])
async def list_agent_runs(
    limit: int = Query(default=20, ge=1, le=MAX_DATA_RECORDS),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    result = await session.scalars(
        select(AgentRun)
        .options(selectinload(AgentRun.events))
        .order_by(AgentRun.started_at.desc())
        .limit(limit)
    )
    return [_serialize_run(run) for run in result.all()]


@router.get("/runs/{run_id}", response_model=AgentRunResponse)
async def get_agent_run(
    run_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    run = await session.scalar(
        select(AgentRun)
        .options(selectinload(AgentRun.events))
        .where(AgentRun.id == run_id)
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Agent execution was not found.")
    return _serialize_run(run)
