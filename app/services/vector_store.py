from typing import TypedDict

from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models

from app.db.models import Document, DocumentChunk


class SearchResult(TypedDict):
    document_id: str
    chunk_id: str
    filename: str
    chunk_index: int
    score: float
    text: str


class VectorStore:
    def __init__(
        self,
        host: str,
        port: int,
        collection_name: str,
        vector_size: int,
        client: AsyncQdrantClient | None = None,
        path: str | None = None,
    ):
        self.collection_name = collection_name
        self.vector_size = vector_size
        if client is not None:
            self.client = client
        elif path:
            # Embedded (local) mode: Qdrant runs in-process and stores data on disk.
            self.client = AsyncQdrantClient(path=path)
        else:
            self.client = AsyncQdrantClient(host=host, port=port)

    async def ensure_collection(self) -> None:
        if not await self.client.collection_exists(self.collection_name):
            await self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(size=self.vector_size, distance=models.Distance.COSINE),
            )
            return

        collection = await self.client.get_collection(self.collection_name)
        vectors = collection.config.params.vectors
        existing_size = vectors.size if isinstance(vectors, models.VectorParams) else None
        if existing_size != self.vector_size:
            raise RuntimeError(
                f"Qdrant collection '{self.collection_name}' stores {existing_size}-dimensional vectors, "
                f"but EMBEDDING_VECTOR_SIZE is {self.vector_size}. Delete the collection or set a "
                "different QDRANT_COLLECTION, then re-upload your documents."
            )

    async def upsert_chunks(
        self,
        document: Document,
        chunks: list[DocumentChunk],
        vectors: list[list[float]],
    ) -> None:
        points = [
            models.PointStruct(
                id=chunk.qdrant_point_id,
                vector=vector,
                payload={
                    "document_id": document.id,
                    "chunk_id": chunk.id,
                    "filename": document.filename,
                    "chunk_index": chunk.chunk_index,
                    "text": chunk.text,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self.client.upsert(collection_name=self.collection_name, points=points)

    async def search(self, query_vector: list[float], top_k: int) -> list[SearchResult]:
        response = await self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=top_k,
            with_payload=True,
        )
        results: list[SearchResult] = []
        for point in response.points:
            payload = point.payload or {}
            results.append(
                SearchResult(
                    document_id=str(payload.get("document_id", "")),
                    chunk_id=str(payload.get("chunk_id", "")),
                    filename=str(payload.get("filename", "")),
                    chunk_index=int(payload.get("chunk_index", 0)),
                    score=float(point.score),
                    text=str(payload.get("text", "")),
                )
            )
        return results

    async def delete_by_document_id(self, document_id: str) -> None:
        await self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
        )

    async def close(self) -> None:
        await self.client.close()
