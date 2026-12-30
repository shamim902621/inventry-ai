import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parents[2] / ".env")


GROQ_API_BASE_URL = os.getenv(
    "GROQ_API_BASE_URL",
    "https://api.groq.com/openai/v1",
).rstrip("/")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_MESSAGE_LENGTH = 4000


def _async_database_url(value: str) -> str:
    value = value.strip()
    for scheme in (
        "postgres://",
        "postgresql://",
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
    ):
        if value.startswith(scheme):
            return f"postgresql+asyncpg://{value[len(scheme):]}"
    return value


DATABASE_URL = _async_database_url(os.getenv("DATABASE_URL", ""))
MAX_DATA_RECORDS = 100
