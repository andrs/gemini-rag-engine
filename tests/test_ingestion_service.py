from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_gemini_client
from app.core.config import Settings
from app.db.models import Document, DocumentStatus
from app.db.repositories import DocumentRepository
from app.services.chunker import WordChunker
from app.services.document_loader import DocumentLoader
from app.services.embedding_service import EmbeddingService
from app.services.gemini import GeminiUnavailableError
from app.services.ingestion_service import IngestionError, IngestionService
from tests.fakes import FakeGeminiModels, make_fake_client

pytestmark = pytest.mark.anyio


class RecordingVectorStore:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.upserted: list[tuple[str, int]] = []

    async def upsert_chunks(self, document: Document, chunks: list, vectors: list[list[float]]) -> None:
        if self.error is not None:
            raise self.error
        self.upserted.append((document.id, len(chunks)))


async def make_document(repository: DocumentRepository, tmp_path: Path, text: str) -> Document:
    path = tmp_path / "doc.md"
    path.write_text(text, encoding="utf-8")
    return await repository.create_document("doc.md", "text/markdown", str(path))


def make_service(repository: DocumentRepository, vector_store: RecordingVectorStore) -> IngestionService:
    embedding_service = EmbeddingService(make_fake_client(FakeGeminiModels()), "gemini-embedding-2", 128)
    return IngestionService(
        repository,
        DocumentLoader(),
        WordChunker(chunk_size=5, overlap=1),
        embedding_service,
        vector_store,  # type: ignore[arg-type]
    )


async def test_index_document_stores_chunks_and_marks_indexed(session: AsyncSession, tmp_path: Path) -> None:
    repository = DocumentRepository(session)
    document = await make_document(repository, tmp_path, "one two three four five six seven eight nine")
    vector_store = RecordingVectorStore()

    chunks_indexed = await make_service(repository, vector_store).index_document(document)

    assert chunks_indexed == 2
    assert vector_store.upserted == [(document.id, 2)]
    assert document.status == DocumentStatus.INDEXED
    assert len(await repository.list_chunks_by_document(document.id)) == 2


async def test_vector_store_failure_rolls_back_chunks_and_marks_failed(session: AsyncSession, tmp_path: Path) -> None:
    repository = DocumentRepository(session)
    document = await make_document(repository, tmp_path, "one two three")
    vector_store = RecordingVectorStore(error=ConnectionError("qdrant down"))

    with pytest.raises(IngestionError, match="Vector indexing failed"):
        await make_service(repository, vector_store).index_document(document)

    assert document.status == DocumentStatus.FAILED
    assert await repository.list_chunks_by_document(document.id) == []


async def test_empty_document_raises_value_error_and_marks_failed(session: AsyncSession, tmp_path: Path) -> None:
    repository = DocumentRepository(session)
    document = await make_document(repository, tmp_path, "  ")

    with pytest.raises(ValueError, match="empty"):
        await make_service(repository, RecordingVectorStore()).index_document(document)

    assert document.status == DocumentStatus.FAILED


@pytest.mark.parametrize("api_key", [None, ""])
def test_gemini_client_requires_api_key(api_key: str | None) -> None:
    settings = Settings(_env_file=None, gemini_api_key=api_key)

    with pytest.raises(GeminiUnavailableError, match="GEMINI_API_KEY"):
        get_gemini_client(settings)
