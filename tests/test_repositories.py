import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, DocumentChunk, DocumentStatus
from app.db.repositories import DocumentRepository
from app.services.chunker import TextChunk

pytestmark = pytest.mark.anyio


async def create_document(repository: DocumentRepository) -> Document:
    return await repository.create_document("a.md", "text/markdown", "/tmp/a.md")


async def test_creates_document(session: AsyncSession) -> None:
    document = await create_document(DocumentRepository(session))
    assert document.id
    assert document.status == DocumentStatus.UPLOADED


async def test_updates_document_status(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)

    await repository.update_document_status(document.id, DocumentStatus.INDEXED)

    stored_document = await repository.get_document(document.id)
    assert stored_document is not None
    assert stored_document.status == "indexed"


async def test_update_status_of_missing_document_returns_none(session: AsyncSession) -> None:
    assert await DocumentRepository(session).update_document_status("missing", DocumentStatus.FAILED) is None


async def test_sets_file_path(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)

    await repository.set_file_path(document, "/tmp/b.md")

    stored_document = await repository.get_document(document.id)
    assert stored_document is not None
    assert stored_document.file_path == "/tmp/b.md"


async def test_creates_chunks(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)
    chunks = await repository.create_chunks(document.id, [TextChunk(0, "one"), TextChunk(1, "two")])
    assert len(chunks) == 2
    assert chunks[0].qdrant_point_id == chunks[0].id


async def test_lists_chunks_by_document(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)
    await repository.create_chunks(document.id, [TextChunk(1, "two"), TextChunk(0, "one")])
    chunks = await repository.list_chunks_by_document(document.id)
    assert [chunk.chunk_index for chunk in chunks] == [0, 1]


async def test_get_document_returns_chunks_in_order(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)
    await repository.create_chunks(document.id, [TextChunk(1, "two"), TextChunk(0, "one")])

    stored_document = await repository.get_document(document.id)

    assert stored_document is not None
    assert [chunk.chunk_index for chunk in stored_document.chunks] == [0, 1]


async def test_deletes_chunks_by_document(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)
    await repository.create_chunks(document.id, [TextChunk(0, "one"), TextChunk(1, "two")])

    assert await repository.delete_chunks_by_document(document.id) == 2
    assert await repository.list_chunks_by_document(document.id) == []


async def test_deletes_document_and_chunks(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)
    await repository.create_chunks(document.id, [TextChunk(0, "one")])
    assert await repository.delete_document(document.id) is True
    assert await repository.get_document(document.id) is None
    assert await repository.list_chunks_by_document(document.id) == []


async def test_sqlite_foreign_keys_are_enabled(session: AsyncSession) -> None:
    assert await session.scalar(text("PRAGMA foreign_keys")) == 1


async def test_database_cascade_deletes_chunks(session: AsyncSession) -> None:
    repository = DocumentRepository(session)
    document = await create_document(repository)
    await repository.create_chunks(document.id, [TextChunk(0, "one")])

    await session.execute(delete(Document).where(Document.id == document.id))
    await session.commit()

    chunk = await session.scalar(select(DocumentChunk).where(DocumentChunk.document_id == document.id))
    assert chunk is None
