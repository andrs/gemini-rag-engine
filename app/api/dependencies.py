from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from google import genai
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, create_session_factory, get_session
from app.db.repositories import DocumentRepository
from app.services.chunker import WordChunker
from app.services.document_loader import DocumentLoader
from app.services.embedding_service import EmbeddingService
from app.services.gemini import GeminiUnavailableError, create_gemini_client
from app.services.ingestion_service import IngestionService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store import VectorStore

SettingsDep = Annotated[Settings, Depends(get_settings)]


# --- Process-wide singletons (created once, reused by every request) ---


@lru_cache
def get_engine() -> AsyncEngine:
    return create_db_engine(get_settings().database_url)


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return create_session_factory(get_engine())


@lru_cache
def get_vector_store() -> VectorStore:
    settings = get_settings()
    return VectorStore(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
        collection_name=settings.qdrant_collection,
        vector_size=settings.embedding_vector_size,
        path=settings.qdrant_path,
    )


@lru_cache
def _build_gemini_client(api_key: str, timeout_seconds: float, max_attempts: int) -> genai.Client:
    return create_gemini_client(api_key, timeout_seconds, max_attempts)


def get_gemini_client(settings: SettingsDep) -> genai.Client:
    if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        raise GeminiUnavailableError("GEMINI_API_KEY is not configured.")
    return _build_gemini_client(
        settings.gemini_api_key.get_secret_value(),
        settings.gemini_timeout_seconds,
        settings.gemini_max_attempts,
    )


async def close_resources() -> None:
    """Release the singletons on shutdown."""
    await get_vector_store().close()
    await get_engine().dispose()


# --- Per-request dependencies ---


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session(get_session_factory()):
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]
GeminiClientDep = Annotated[genai.Client, Depends(get_gemini_client)]


def get_document_repository(session: SessionDep) -> DocumentRepository:
    return DocumentRepository(session)


RepositoryDep = Annotated[DocumentRepository, Depends(get_document_repository)]


def get_embedding_service(client: GeminiClientDep, settings: SettingsDep) -> EmbeddingService:
    return EmbeddingService(
        client=client,
        model=settings.embedding_model,
        dimensions=settings.embedding_vector_size,
    )


EmbeddingServiceDep = Annotated[EmbeddingService, Depends(get_embedding_service)]


def get_ingestion_service(
    repository: RepositoryDep,
    embedding_service: EmbeddingServiceDep,
    vector_store: VectorStoreDep,
) -> IngestionService:
    return IngestionService(repository, DocumentLoader(), WordChunker(), embedding_service, vector_store)


def get_retrieval_service(embedding_service: EmbeddingServiceDep, vector_store: VectorStoreDep) -> RetrievalService:
    return RetrievalService(embedding_service, vector_store)


RetrievalServiceDep = Annotated[RetrievalService, Depends(get_retrieval_service)]


def get_llm_service(client: GeminiClientDep, settings: SettingsDep) -> LLMService:
    return LLMService(client=client, model=settings.gemini_model)


def get_rag_service(
    retrieval_service: RetrievalServiceDep,
    llm_service: Annotated[LLMService, Depends(get_llm_service)],
) -> RAGService:
    return RAGService(retrieval_service, llm_service)


IngestionServiceDep = Annotated[IngestionService, Depends(get_ingestion_service)]
RAGServiceDep = Annotated[RAGService, Depends(get_rag_service)]
