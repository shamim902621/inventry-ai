from fastapi import APIRouter, HTTPException

from app.ai.groq_service import AIProviderError, AIServiceUnavailable
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.conversation_store import ConversationNotFound, conversation_store


router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        reply = await conversation_store.chat(request.session_id, request.message)
    except ConversationNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found. Create a new conversation and try again.",
        ) from exc
    except AIServiceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return ChatResponse(
        session_id=request.session_id,
        reply=reply,
        voice_enabled=request.voice_enabled,
    )
