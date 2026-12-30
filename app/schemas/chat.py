from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.config import MAX_MESSAGE_LENGTH


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    voice_enabled: bool = True

    @field_validator("session_id", "message")
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank.")
        return value


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    demo_data: Literal[True] = True
    voice_enabled: bool


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class ConversationResponse(BaseModel):
    session_id: str
    messages: list[ConversationMessage]


class DeleteConversationResponse(BaseModel):
    deleted: bool = True
