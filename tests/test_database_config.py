import pytest

from app.core.config import _async_database_url


@pytest.mark.parametrize(
    ("configured_url", "expected_url"),
    [
        ("postgres://db.example/jonah", "postgresql+asyncpg://db.example/jonah"),
        ("postgresql://db.example/jonah", "postgresql+asyncpg://db.example/jonah"),
        (
            "postgresql+psycopg://db.example/jonah",
            "postgresql+asyncpg://db.example/jonah",
        ),
        (
            "postgresql+psycopg2://db.example/jonah",
            "postgresql+asyncpg://db.example/jonah",
        ),
        (
            "postgresql+asyncpg://db.example/jonah",
            "postgresql+asyncpg://db.example/jonah",
        ),
        ("sqlite+aiosqlite:///:memory:", "sqlite+aiosqlite:///:memory:"),
    ],
)
def test_database_url_uses_async_postgresql_driver(
    configured_url: str,
    expected_url: str,
) -> None:
    assert _async_database_url(configured_url) == expected_url
