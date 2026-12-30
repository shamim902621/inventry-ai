import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TypeVar

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.seed import seed_demo_data
from app.db import session as database_session


T = TypeVar("T")


@pytest.fixture
def with_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    async def run(operation: Callable[[], Awaitable[T]]) -> T:
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{tmp_path / 'jonah-test.sqlite'}",
            pool_pre_ping=True,
        )
        @event.listens_for(engine.sync_engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        monkeypatch.setattr(database_session, "_engine", engine)
        monkeypatch.setattr(
            database_session,
            "_session_factory",
            async_sessionmaker(engine, expire_on_commit=False),
        )
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await seed_demo_data()
        try:
            return await operation()
        finally:
            await engine.dispose()
            monkeypatch.setattr(database_session, "_engine", None)
            monkeypatch.setattr(database_session, "_session_factory", None)

    return run


def run_with_database(with_database, operation):
    return asyncio.run(with_database(operation))
