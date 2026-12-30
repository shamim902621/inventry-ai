import asyncio

from app.db import seed, session


def test_database_initialization_migrates_before_tables_and_seeding(monkeypatch) -> None:
    events: list[str] = []

    class FakeConnection:
        async def run_sync(self, _operation) -> None:
            events.append("create_tables")

    class FakeBegin:
        async def __aenter__(self) -> FakeConnection:
            return FakeConnection()

        async def __aexit__(self, *_exc_info) -> None:
            return None

    class FakeEngine:
        def begin(self) -> FakeBegin:
            return FakeBegin()

    async def record_seed() -> None:
        events.append("seed")

    monkeypatch.setattr(session, "_apply_migrations", lambda: events.append("migrate"))
    monkeypatch.setattr(session, "get_engine", lambda: FakeEngine())
    monkeypatch.setattr(seed, "seed_demo_data", record_seed)

    asyncio.run(session.initialize_database())

    assert events == ["migrate", "create_tables", "seed"]
