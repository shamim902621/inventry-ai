from fastapi import APIRouter, HTTPException

from app.schemas.chat import (
    ConversationMessage,
    ConversationResponse,
    DeleteConversationResponse,
)
from app.schemas.data import ConversationSummaryResponse
from app.services.conversation_store import ConversationNotFound, conversation_store


router = APIRouter(prefix="/conversations")


@router.post("", response_model=ConversationResponse, status_code=201)
async def create_conversation() -> ConversationResponse:
    session_id = await conversation_store.create()
    return ConversationResponse(session_id=session_id, messages=[])


@router.get("", response_model=list[ConversationSummaryResponse])
async def list_conversations() -> list[dict[str, object]]:
    return await conversation_store.list()


@router.get("/{session_id}", response_model=ConversationResponse)
async def get_conversation(session_id: str) -> ConversationResponse:
    try:
        messages = await conversation_store.get(session_id)
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail="Conversation not found.") from exc
    return ConversationResponse(
        session_id=session_id,
        messages=[ConversationMessage.model_validate(message) for message in messages],
    )


@router.delete("/{session_id}", response_model=DeleteConversationResponse)
async def delete_conversation(session_id: str) -> DeleteConversationResponse:
    await conversation_store.delete(session_id)
    return DeleteConversationResponse()
