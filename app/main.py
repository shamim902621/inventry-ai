import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import agents, asap, chat, conversations, oracle, voice
from app.core.config import FRONTEND_ORIGINS
from app.db.session import close_database, initialize_database


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await initialize_database()
    except Exception as exc:
        logger.error("Database initialization failed error_type=%s", type(exc).__name__)
        raise
    yield
    await close_database()


api = FastAPI(title="Jonah AI Prototype", version="0.2.0", lifespan=lifespan)

api.include_router(chat.router, prefix="/api/v1", tags=["chat"])
api.include_router(voice.router, prefix="/api/v1", tags=["voice"])
api.include_router(conversations.router, prefix="/api/v1", tags=["conversations"])
api.include_router(oracle.router, prefix="/api/v1")
api.include_router(asap.router, prefix="/api/v1")
api.include_router(agents.router, prefix="/api/v1")


@api.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


app = CORSMiddleware(
    app=api,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)
