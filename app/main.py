from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import ask, documents, search
from app.api.dependencies import close_resources, get_engine, get_vector_store
from app.api.errors import register_exception_handlers
from app.core.config import get_settings
from app.core.database import create_tables


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    get_settings().upload_dir.mkdir(parents=True, exist_ok=True)
    await create_tables(get_engine())
    await get_vector_store().ensure_collection()
    yield
    await close_resources()


app = FastAPI(title="semantic-search-mvp", lifespan=lifespan)
register_exception_handlers(app)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(documents.router)
app.include_router(search.router)
app.include_router(ask.router)
