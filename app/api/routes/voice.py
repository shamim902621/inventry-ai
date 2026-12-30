from fastapi import APIRouter, File, HTTPException, UploadFile

from app.ai.groq_service import (
    AIProviderError,
    AIServiceUnavailable,
    transcribe_audio,
)
from app.core.config import MAX_AUDIO_BYTES


router = APIRouter(prefix="/voice")


@router.post("/transcribe")
async def transcribe(audio: UploadFile = File(...)) -> dict[str, str]:
    if not audio.content_type or not audio.content_type.startswith("audio/"):
        raise HTTPException(status_code=415, detail="Upload an audio recording.")
    content = await audio.read(MAX_AUDIO_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The recording is empty.")
    if len(content) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="The recording exceeds the 25 MB limit.")
    try:
        text = await transcribe_audio(
            audio.filename or "recording.webm",
            content,
            audio.content_type,
        )
    except AIServiceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"text": text}
