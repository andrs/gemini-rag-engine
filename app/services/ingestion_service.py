import asyncio
import logging

from app.db.models import Document, DocumentStatus
from app.db.repositories import DocumentRepository
from app.services.chunker import WordChunker
from app.services.document_loader import DocumentLoader
from app.services.embedding_service import EmbeddingService
from app.services.gemini import GeminiError
from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)


class IngestionError(Exception):
    pass


class IngestionService:
    def __init__(
        self,
        repository: DocumentRepository,
        document_loader: DocumentLoader,
        chunker: WordChunker,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
    ):
        self.repository = repository
        self.document_loader = document_loader
        self.chunker = chunker
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    async def index_document(self, document: Document) -> int:
        """Load, chunk, embed, and store one document. Returns the number of chunks indexed.

        Raises ValueError for unusable documents, GeminiError when embedding
        fails, and IngestionError for anything else. In every failure case the
        document is marked as failed first.
        """
        try:
            chunks_indexed = await self._index(document)
        except (ValueError, GeminiError, IngestionError):
            await self.repository.update_document_status(document.id, DocumentStatus.FAILED)
            raise
        except Exception as exc:
            logger.exception("Unexpected ingestion failure for document %s", document.id)
            await self.repository.update_document_status(document.id, DocumentStatus.FAILED)
            raise IngestionError("Document ingestion failed.") from exc

        await self.repository.update_document_status(document.id, DocumentStatus.INDEXED)
        return chunks_indexed

    async def _index(self, document: Document) -> int:
        # Reading the file is blocking I/O, so it runs in a worker thread.
        text = await asyncio.to_thread(self.document_loader.load, document.file_path)
        chunks = self.chunker.split(text)
        if not chunks:
            raise ValueError("Document does not contain any indexable text.")

        vectors = await self.embedding_service.embed_documents(
            [chunk.text for chunk in chunks],
            title=document.filename,
        )
        db_chunks = await self.repository.create_chunks(document.id, chunks)
        try:
            await self.vector_store.upsert_chunks(document, db_chunks, vectors)
        except Exception as exc:
            # Keep SQLite and Qdrant consistent: no chunk rows without vectors.
            await self.repository.delete_chunks_by_document(document.id)
            raise IngestionError("Vector indexing failed.") from exc
        return len(db_chunks)
