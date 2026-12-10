from uuid import uuid4

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Document, DocumentChunk, DocumentStatus, utc_now
from app.services.chunker import TextChunk


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_document(
        self,
        filename: str,
        content_type: str,
        file_path: str,
        status: DocumentStatus = DocumentStatus.UPLOADED,
    ) -> Document:
        document = Document(
            id=str(uuid4()),
            filename=filename,
            content_type=content_type,
            file_path=file_path,
            status=status,
        )
        self.session.add(document)
        await self.session.commit()
        return document

    async def set_file_path(self, document: Document, file_path: str) -> Document:
        document.file_path = file_path
        await self.session.commit()
        return document

    async def update_document_status(self, document_id: str, status: DocumentStatus) -> Document | None:
        document = await self.session.get(Document, document_id)
        if document is None:
            return None
        document.status = status
        document.updated_at = utc_now()
        await self.session.commit()
        return document

    async def list_documents(self) -> list[Document]:
        result = await self.session.scalars(select(Document).order_by(Document.created_at.desc()))
        return list(result.all())

    async def get_document(self, document_id: str) -> Document | None:
        statement = (
            select(Document)
            .where(Document.id == document_id)
            .options(selectinload(Document.chunks))
            .execution_options(populate_existing=True)
        )
        return await self.session.scalar(statement)

    async def delete_document(self, document_id: str) -> bool:
        document = await self.get_document(document_id)
        if document is None:
            return False
        await self.session.delete(document)
        await self.session.commit()
        return True

    async def create_chunks(self, document_id: str, chunks: list[TextChunk]) -> list[DocumentChunk]:
        db_chunks = []
        for chunk in chunks:
            chunk_id = str(uuid4())
            db_chunks.append(
                DocumentChunk(
                    id=chunk_id,
                    document_id=document_id,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    # The SQLite chunk id doubles as the Qdrant point id.
                    qdrant_point_id=chunk_id,
                )
            )
        self.session.add_all(db_chunks)
        await self.session.commit()
        return db_chunks

    async def list_chunks_by_document(self, document_id: str) -> list[DocumentChunk]:
        statement = (
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index.asc())
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def delete_chunks_by_document(self, document_id: str) -> int:
        result = await self.session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        await self.session.commit()
        assert isinstance(result, CursorResult)  # DELETE statements always return one
        return result.rowcount
