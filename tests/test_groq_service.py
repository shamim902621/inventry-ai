import asyncio
import json
import logging

import httpx
import pytest

from app.ai import groq_service
from app.ai.groq_service import AIProviderError, AIServiceUnavailable
from app.core.config import GROQ_MODEL, GROQ_STT_MODEL


def test_groq_chat_and_transcription_use_groq_api(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    requests: list[httpx.Request] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.headers["authorization"] == "Bearer test-groq-key"

        if request.url.path == "/openai/v1/chat/completions":
            payload = json.loads(request.content)
            assert payload["model"] == GROQ_MODEL
            assert payload["messages"][-1] == {"role": "user", "content": "Hello"}
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": " Hi there. "}}]},
            )
        if request.url.path == "/openai/v1/audio/transcriptions":
            assert GROQ_STT_MODEL in request.content.decode()
            return httpx.Response(200, json={"text": "spoken words"})
        raise AssertionError(f"Unexpected Groq API endpoint: {request.url.path}")

    original_async_client = httpx.AsyncClient

    def mock_async_client(*args, **kwargs) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handle_request)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr(groq_service.httpx, "AsyncClient", mock_async_client)

    async def call_groq() -> tuple[str, str]:
        reply = await groq_service.generate_reply([{"role": "user", "content": "Hello"}])
        transcript = await groq_service.transcribe_audio(
            "recording.wav",
            b"recorded audio",
            "audio/wav",
        )
        return reply, transcript

    assert asyncio.run(call_groq()) == ("Hi there.", "spoken words")
    assert [request.url.path for request in requests] == [
        "/openai/v1/chat/completions",
        "/openai/v1/audio/transcriptions",
    ]


def test_groq_rate_limit_is_logged_and_returned_without_api_key(monkeypatch, caplog) -> None:
    api_key = "gsk_test-secret-token-1234567890"
    monkeypatch.setenv("GROQ_API_KEY", api_key)

    def handle_request(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"x-request-id": "request-123"},
            json={
                "error": {
                    "message": f"Rate limited; received {api_key}",
                    "type": "rate_limit_error",
                    "code": "rate_limit_exceeded",
                },
            },
        )

    original_async_client = httpx.AsyncClient

    def mock_async_client(*args, **kwargs) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handle_request)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr(groq_service.httpx, "AsyncClient", mock_async_client)
    caplog.set_level(logging.ERROR, logger="app.ai.groq_service")

    with pytest.raises(AIProviderError, match="rate limit") as exc_info:
        asyncio.run(groq_service.generate_reply([{"role": "user", "content": "Hello"}]))

    assert exc_info.value.status_code == 429
    assert api_key not in str(exc_info.value)
    assert api_key not in caplog.text
    assert "rate_limit_exceeded" in caplog.text
    assert "request-123" in caplog.text


def test_groq_payload_limit_has_safe_diagnostic(monkeypatch, caplog) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    def handle_request(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            413,
            headers={"x-request-id": "request-413"},
            json={
                "error": {
                    "message": "request too large",
                    "type": "request_too_large",
                    "code": "request_too_large",
                },
            },
        )

    original_async_client = httpx.AsyncClient

    def mock_async_client(*args, **kwargs) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handle_request)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr(groq_service.httpx, "AsyncClient", mock_async_client)
    caplog.set_level(logging.ERROR, logger="app.ai.groq_service")

    with pytest.raises(AIProviderError, match="prompt.*too large") as exc_info:
        asyncio.run(
            groq_service.generate_agent_completion(
                "system",
                json.dumps({"query": "compare inventory", "records": []}),
            )
        )

    assert exc_info.value.status_code == 413
    assert "request_bytes=" in caplog.text
    assert "request-413" in caplog.text
    assert "test-groq-key" not in caplog.text


def test_missing_groq_api_key_fails_before_network_request(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(AIServiceUnavailable, match="GROQ_API_KEY"):
        asyncio.run(groq_service.generate_reply([{"role": "user", "content": "Hello"}]))


def test_groq_timeout_returns_gateway_timeout_without_secret(monkeypatch, caplog) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    def handle_request(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("upstream timed out", request=request)

    original_async_client = httpx.AsyncClient

    def mock_async_client(*args, **kwargs) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handle_request)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr(groq_service.httpx, "AsyncClient", mock_async_client)
    caplog.set_level(logging.ERROR, logger="app.ai.groq_service")

    with pytest.raises(AIProviderError, match="timed out") as exc_info:
        asyncio.run(groq_service.generate_reply([{"role": "user", "content": "Hello"}]))

    assert exc_info.value.status_code == 504
    assert "ReadTimeout" in caplog.text
    assert "test-groq-key" not in caplog.text
