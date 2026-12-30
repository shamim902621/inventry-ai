import json as json_module
import logging
import os
import re

import httpx

from app.core.config import (
    GROQ_API_BASE_URL,
    GROQ_MODEL,
    GROQ_STT_MODEL,
)
from app.data.demo_scenarios import demo_context


logger = logging.getLogger(__name__)
_TOKEN_PATTERN = re.compile(r"(?i)\b(?:gsk_|xai-|xai_|sk-)[A-Za-z0-9_-]{8,}\b")


class AIServiceUnavailable(Exception):
    pass


class AIProviderError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


SYSTEM_PROMPT = """You are Jonah AI, an intelligent enterprise supply chain assistant.

Help procurement managers, supply chain managers, warehouse managers, and business
executives understand procurement, purchase orders, suppliers, inventory, shortages,
shipments, logistics, invoices, supplier performance, risks, and business analytics.
Explain complex operational situations simply. Be professional, friendly, conversational,
and concise. Reply in the language the user uses: English, Hindi, or Hinglish. Maintain
conversation context and resolve follow-up references from the conversation.

The only connected business records are the DEMO SCENARIOS below. They are illustrative
demo data, not actual customer or live operational data. Never present them as real
customer data. Never invent PO numbers, supplier records, quantities, dates, shipment
states, or financial information. If a fact is not in the demo scenarios, say it is not
available in the connected demo data. General explanations are fine, but label hypothetical
examples clearly. Do not claim to have performed actions or accessed external systems.

DEMO SCENARIOS (all records are labeled demo data):
"""


def _client(timeout: float = 60.0) -> httpx.AsyncClient:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        logger.error("Groq client unavailable: GROQ_API_KEY is missing from backend process environment")
        raise AIServiceUnavailable("Groq is not configured. Set GROQ_API_KEY in the backend environment.")
    return httpx.AsyncClient(
        base_url=GROQ_API_BASE_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=timeout,
    )


def _safe_text(value: str, api_key: str) -> str:
    if api_key:
        value = value.replace(api_key, "[REDACTED]")
    return " ".join(_TOKEN_PATTERN.sub("[REDACTED]", value).split())[:500]


def _upstream_error(response: httpx.Response, operation: str, api_key: str) -> AIProviderError:
    status_code = response.status_code
    request_id = response.headers.get("x-request-id", "unavailable")
    error_type = ""
    error_code = ""
    message = ""
    try:
        payload = response.json()
    except ValueError:
        payload = {}

    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    if isinstance(error, dict):
        error_type = str(error.get("type", ""))
        error_code = str(error.get("code", ""))
        message = str(error.get("message", ""))
    elif isinstance(error, str):
        message = error

    logger.error(
        "Groq API error operation=%s status=%d request_id=%s error_type=%s "
        "error_code=%s message=%s",
        operation,
        status_code,
        _safe_text(request_id, api_key),
        _safe_text(error_type, api_key),
        _safe_text(error_code, api_key),
        _safe_text(message, api_key),
    )

    if status_code == 429:
        return AIProviderError(
            "Groq rate limit or quota reached. Wait and check your Groq account limits.",
            status_code=429,
        )
    if status_code in (401, 403):
        return AIProviderError(
            "Groq rejected the API key. Verify GROQ_API_KEY and the key's account access."
        )
    if status_code == 404 or error_code in {
        "model_not_found",
        "model_not_available",
        "model_decommissioned",
        "model_access_denied",
    }:
        return AIProviderError(
            "The configured Groq model is unavailable. Check GROQ_MODEL in the backend environment."
        )
    if status_code >= 500:
        return AIProviderError(
            "Groq is temporarily unavailable. Try again shortly.",
            status_code=503,
        )
    if status_code == 400:
        return AIProviderError(
            "Groq rejected the request. Check the configured model and request settings."
        )
    if status_code == 413:
        return AIProviderError(
            "Groq rejected a prompt that was too large. Start a new conversation "
            "or narrow the question.",
            status_code=413,
        )
    return AIProviderError(f"Groq request failed with HTTP {status_code}.")


async def _post(
    path: str,
    operation: str,
    *,
    timeout: float = 60.0,
    json: dict[str, object] | None = None,
    data: dict[str, str] | None = None,
    files: dict[str, tuple[str, bytes, str]] | None = None,
) -> httpx.Response:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    client = _client(timeout=timeout)
    try:
        async with client:
            response = await client.post(path, json=json, data=data, files=files)
    except httpx.TimeoutException as exc:
        logger.error(
            "Groq API timeout operation=%s error_type=%s",
            operation,
            type(exc).__name__,
        )
        raise AIProviderError(
            "The Groq request timed out. Try again shortly.",
            status_code=504,
        ) from exc
    except httpx.RequestError as exc:
        logger.error(
            "Groq API transport failure operation=%s error_type=%s",
            operation,
            type(exc).__name__,
        )
        raise AIProviderError("Could not connect to Groq. Check the backend network and try again.") from exc

    if response.is_error:
        if response.status_code == 413 and json is not None:
            request_size = len(
                json_module.dumps(json, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            )
            logger.error(
                "Groq request rejected as too large operation=%s request_bytes=%d",
                operation,
                request_size,
            )
        raise _upstream_error(response, operation, api_key)
    return response


def _invalid_response(operation: str, response: httpx.Response, api_key: str) -> AIProviderError:
    logger.error(
        "Groq API returned an invalid response operation=%s status=%d request_id=%s",
        operation,
        response.status_code,
        _safe_text(response.headers.get("x-request-id", "unavailable"), api_key),
    )
    return AIProviderError("Groq returned an invalid response. Try again shortly.")


async def _chat_completion(
    messages: list[dict[str, str]],
    *,
    json_output: bool = False,
) -> str:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    request: dict[str, object] = {
        "model": GROQ_MODEL,
        "temperature": 0.3,
        "messages": messages,
    }
    if json_output:
        request["response_format"] = {"type": "json_object"}
    response = await _post(
        "/chat/completions",
        "chat",
        json=request,
    )
    try:
        reply = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise _invalid_response("chat", response, api_key) from exc

    if not isinstance(reply, str) or not reply.strip():
        raise AIProviderError("Groq returned an empty response.")
    return reply.strip()


async def generate_reply(history: list[dict[str, str]]) -> str:
    return await _chat_completion(
        [
            {"role": "system", "content": f"{SYSTEM_PROMPT}\n{demo_context()}"},
            *history,
        ],
    )


async def generate_agent_completion(
    system_prompt: str,
    user_content: str,
    *,
    json_output: bool = False,
) -> str:
    return await _chat_completion(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        json_output=json_output,
    )


async def transcribe_audio(filename: str, content: bytes, content_type: str) -> str:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    response = await _post(
        "/audio/transcriptions",
        "transcription",
        timeout=120.0,
        data={"model": GROQ_STT_MODEL},
        files={"file": (filename, content, content_type)},
    )
    try:
        transcript = response.json()["text"]
    except (ValueError, KeyError, TypeError) as exc:
        raise _invalid_response("transcription", response, api_key) from exc

    if not isinstance(transcript, str) or not transcript.strip():
        raise AIProviderError("No speech could be recognized in this recording.")
    return transcript


