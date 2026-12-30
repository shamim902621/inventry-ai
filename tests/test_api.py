import asyncio
from uuid import UUID

import httpx

from app.agents import workflow
from app.ai.groq_service import AIProviderError
from app.db.session import get_db
from app.main import api, app
from conftest import run_with_database


async def mocked_completion(system_prompt: str, user_content: str, *, json_output: bool = False) -> str:
    if "Orchestrator Agent" in system_prompt:
        return '{"intent":"general","agents":[]}'
    if "Data Agent" in system_prompt:
        return "{}"
    if "Response Agent" in system_prompt:
        return "Hello from the mocked Groq response."
    return "Verified specialist summary."


def test_conversation_create_fetch_chat_delete_and_recreate(with_database, monkeypatch) -> None:
    monkeypatch.setattr(workflow, "generate_agent_completion", mocked_completion)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            first_created = await client.post("/api/v1/conversations")
            first_id = first_created.json()["session_id"]
            UUID(first_id)
            initial_history = await client.get(f"/api/v1/conversations/{first_id}")
            chat = await client.post(
                "/api/v1/chat",
                json={"session_id": first_id, "message": "Hello Jonah"},
            )
            saved_history = await client.get(f"/api/v1/conversations/{first_id}")
            listed = await client.get("/api/v1/conversations")
            deleted = await client.delete(f"/api/v1/conversations/{first_id}")
            deleted_history = await client.get(f"/api/v1/conversations/{first_id}")
            second_created = await client.post("/api/v1/conversations")
            second_id = second_created.json()["session_id"]
            recreated_history = await client.get(f"/api/v1/conversations/{second_id}")

        assert first_created.status_code == 201
        assert second_created.status_code == 201
        assert first_id != second_id
        assert initial_history.status_code == 200
        assert initial_history.json()["messages"] == []
        assert chat.status_code == 200
        assert chat.json() == {
            "session_id": first_id,
            "reply": "Hello from the mocked Groq response.",
            "demo_data": True,
            "voice_enabled": True,
        }
        assert saved_history.status_code == 200
        assert [message["role"] for message in saved_history.json()["messages"]] == [
            "user",
            "assistant",
        ]
        assert listed.status_code == 200
        assert listed.json()[0]["session_id"] == first_id
        assert deleted.status_code == 200
        assert deleted_history.status_code == 404
        assert recreated_history.status_code == 200
        assert recreated_history.json()["session_id"] == second_id
        assert recreated_history.json()["messages"] == []

    run_with_database(with_database, exercise)


def test_chat_rejects_unknown_conversation_without_starting_agents(with_database) -> None:
    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={"session_id": "not-a-session", "message": "Hello"},
            )
        assert response.status_code == 404
        assert response.json()["detail"].startswith("Conversation not found.")

    run_with_database(with_database, exercise)


def test_groq_upstream_error_is_returned_without_changing_chat_contract(
    with_database,
    monkeypatch,
) -> None:
    async def fail_with_rate_limit(
        system_prompt: str,
        user_content: str,
        *,
        json_output: bool = False,
    ) -> str:
        raise AIProviderError(
            "Groq rate limit or quota reached. Wait and check your Groq account limits.",
            status_code=429,
        )

    monkeypatch.setattr(workflow, "generate_agent_completion", fail_with_rate_limit)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            created = await client.post("/api/v1/conversations")
            response = await client.post(
                "/api/v1/chat",
                json={
                    "session_id": created.json()["session_id"],
                    "message": "Hello",
                },
            )
        assert response.status_code == 429
        assert "rate limit" in response.json()["detail"]

    run_with_database(with_database, exercise)


def test_chat_returns_clear_503_when_backend_key_is_missing(
    with_database,
    monkeypatch,
    caplog,
) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    caplog.set_level("ERROR", logger="app.ai.groq_service")

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            created = await client.post("/api/v1/conversations")
            response = await client.post(
                "/api/v1/chat",
                json={
                    "session_id": created.json()["session_id"],
                    "message": "Hello",
                },
            )
        assert response.status_code == 503
        assert response.json()["detail"] == (
            "Groq is not configured. Set GROQ_API_KEY in the backend environment."
        )
        assert "GROQ_API_KEY is missing" in caplog.text

    run_with_database(with_database, exercise)


def test_chat_rejects_blank_message() -> None:
    async def submit_blank_message() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.post(
                "/api/v1/chat",
                json={"session_id": "validation-test", "message": "   "},
            )

    response = asyncio.run(submit_blank_message())
    assert response.status_code == 422


def test_localhost_and_loopback_origins_are_allowed() -> None:
    async def send_preflight() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.options(
                "/api/v1/chat",
                headers={
                    "Origin": "http://127.0.0.1:3000",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )

    response = asyncio.run(send_preflight())
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"


def test_cors_headers_are_present_on_unhandled_server_errors(monkeypatch) -> None:
    async def fail_database():
        raise RuntimeError("simulated database failure")

    monkeypatch.setitem(api.dependency_overrides, get_db, fail_database)

    async def request_failed_route() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            return await client.get(
                "/api/v1/oracle/suppliers",
                headers={"Origin": "http://localhost:3000"},
            )

    response = asyncio.run(request_failed_route())
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"

