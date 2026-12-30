import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agents.execution_store import create_agent_run
from app.agents.workflow import run_supply_chain_workflow
from app.db.models import Conversation, ConversationMessage
from app.db.session import get_session_factory


logger = logging.getLogger(__name__)

MAX_CONTEXT_MESSAGES = 8
MAX_CONTEXT_MESSAGE_CHARS = 1200


def _trim_context_message(content: str) -> str:
    if len(content) <= MAX_CONTEXT_MESSAGE_CHARS:
        return content
    marker = "\n[Earlier message content shortened]\n"
    half_length = (MAX_CONTEXT_MESSAGE_CHARS - len(marker)) // 2
    return (
        f"{content[:half_length]}{marker}"
        f"{content[-half_length:]}"
    )


class ConversationNotFound(Exception):
    pass


class ConversationStore:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock_for(self, session_id: str) -> asyncio.Lock:
        if session_id not in self._locks:
            self._locks[session_id] = asyncio.Lock()
        return self._locks[session_id]

    async def create(self) -> str:
        session_id = uuid4()
        async with get_session_factory()() as session:
            session.add(Conversation(id=session_id))
            await session.commit()
        logger.info("Conversation created session_id=%s", session_id)
        return str(session_id)

    async def chat(self, session_id: str, message: str) -> str:
        try:
            conversation_id = UUID(session_id)
        except ValueError as exc:
            raise ConversationNotFound from exc

        async with self._lock_for(session_id):
            async with get_session_factory()() as session:
                conversation = await session.get(Conversation, conversation_id)
                if conversation is None:
                    logger.warning("Chat requested for unknown conversation session_id=%s", session_id)
                    raise ConversationNotFound
                result = await session.scalars(
                    select(ConversationMessage)
                    .where(ConversationMessage.conversation_id == conversation_id)
                    .order_by(ConversationMessage.created_at.desc())
                    .limit(MAX_CONTEXT_MESSAGES)
                )
                previous = list(reversed(result.all()))
                history = [
                    {
                        "role": item.role,
                        "content": _trim_context_message(item.content),
                    }
                    for item in previous
                ]

            run_id = await create_agent_run(session_id, message)
            reply = await run_supply_chain_workflow(
                session_id=session_id,
                run_id=str(run_id),
                user_query=message,
                conversation_history=history,
            )
            now = datetime.now(UTC)
            async with get_session_factory()() as session:
                conversation = await session.get(Conversation, conversation_id)
                if conversation is None:
                    raise ConversationNotFound
                session.add_all(
                    [
                        ConversationMessage(
                            conversation_id=conversation_id,
                            role="user",
                            content=message,
                            created_at=now,
                        ),
                        ConversationMessage(
                            conversation_id=conversation_id,
                            role="assistant",
                            content=reply,
                            created_at=now,
                        ),
                    ]
                )
                conversation.updated_at = now
                await session.commit()
            return reply

    async def get(self, session_id: str) -> list[dict[str, str]]:
        try:
            conversation_id = UUID(session_id)
        except ValueError as exc:
            raise ConversationNotFound from exc
        async with get_session_factory()() as session:
            conversation = await session.scalar(
                select(Conversation)
                .options(selectinload(Conversation.messages))
                .where(Conversation.id == conversation_id)
            )
            if conversation is None:
                logger.warning("Conversation not found session_id=%s", session_id)
                raise ConversationNotFound
            return [
                {
                    "role": item.role,
                    "content": item.content,
                    "created_at": item.created_at.isoformat(),
                }
                for item in conversation.messages
            ]

    async def list(self, limit: int = 100) -> list[dict[str, object]]:
        async with get_session_factory()() as session:
            result = await session.scalars(
                select(Conversation)
                .options(selectinload(Conversation.messages))
                .order_by(Conversation.updated_at.desc())
                .limit(limit)
            )
            conversations = result.all()
            return [
                {
                    "session_id": conversation.id,
                    "title": next(
                        (
                            item.content[:100]
                            for item in conversation.messages
                            if item.role == "user"
                        ),
                        "New conversation",
                    ),
                    "created_at": conversation.created_at,
                    "updated_at": conversation.updated_at,
                }
                for conversation in conversations
            ]

    async def delete(self, session_id: str) -> None:
        try:
            conversation_id = UUID(session_id)
        except ValueError:
            return
        async with self._lock_for(session_id):
            async with get_session_factory()() as session:
                conversation = await session.get(Conversation, conversation_id)
                if conversation is not None:
                    await session.delete(conversation)
                    await session.commit()
        logger.info("Conversation deleted session_id=%s", session_id)


conversation_store = ConversationStore()
