import pytest
from qdrant_client import AsyncQdrantClient

from app.db.models import Document, DocumentChunk
from app.services.vector_store import VectorStore

pytestmark = pytest.mark.anyio


def make_store(client: AsyncQdrantClient, vector_size: int = 3) -> VectorStore:
    return VectorStore(
        host="unused",
        port=0,
        collection_name="documents",
        vector_size=vector_size,
        client=client,
    )


@pytest.fixture
async def client():
    # Qdrant's in-memory mode: the real client API, no server.
    qdrant = AsyncQdrantClient(":memory:")
    yield qdrant
    await qdrant.close()


def make_document(document_id: str, filename: str) -> Document:
    return Document(id=document_id, filename=filename, content_type="text/markdown", file_path="")


def make_chunk(chunk_id: str, document_id: str, index: int, text: str) -> DocumentChunk:
    return DocumentChunk(id=chunk_id, document_id=document_id, chunk_index=index, text=text, qdrant_point_id=chunk_id)


TRAVEL_ID = "11111111-1111-1111-1111-111111111111"
SECURITY_ID = "22222222-2222-2222-2222-222222222222"


async def index_two_documents(store: VectorStore) -> None:
    await store.ensure_collection()
    await store.upsert_chunks(
        make_document("doc-travel", "travel_policy.md"),
        [make_chunk(TRAVEL_ID, "doc-travel", 2, "International travel requires manager approval.")],
        [[1.0, 0.0, 0.0]],
    )
    await store.upsert_chunks(
        make_document("doc-security", "security_policy.md"),
        [make_chunk(SECURITY_ID, "doc-security", 0, "Report incidents within one hour.")],
        [[0.0, 1.0, 0.0]],
    )


async def test_ensure_collection_is_idempotent(client: AsyncQdrantClient) -> None:
    store = make_store(client)
    await store.ensure_collection()
    await store.ensure_collection()
    assert await client.collection_exists("documents")


async def test_ensure_collection_rejects_vector_size_mismatch(client: AsyncQdrantClient) -> None:
    await make_store(client, vector_size=3).ensure_collection()

    with pytest.raises(RuntimeError, match="EMBEDDING_VECTOR_SIZE"):
        await make_store(client, vector_size=8).ensure_collection()


async def test_search_returns_ranked_results_with_payload(client: AsyncQdrantClient) -> None:
    store = make_store(client)
    await index_two_documents(store)

    results = await store.search([0.9, 0.1, 0.0], top_k=5)

    assert [result["filename"] for result in results] == ["travel_policy.md", "security_policy.md"]
    best = results[0]
    assert best["document_id"] == "doc-travel"
    assert best["chunk_id"] == TRAVEL_ID
    assert best["chunk_index"] == 2
    assert best["text"] == "International travel requires manager approval."
    assert best["score"] > results[1]["score"]


async def test_search_respects_top_k(client: AsyncQdrantClient) -> None:
    store = make_store(client)
    await index_two_documents(store)

    assert len(await store.search([0.9, 0.1, 0.0], top_k=1)) == 1


async def test_delete_by_document_id_removes_only_that_document(client: AsyncQdrantClient) -> None:
    store = make_store(client)
    await index_two_documents(store)

    await store.delete_by_document_id("doc-travel")

    results = await store.search([0.9, 0.1, 0.0], top_k=5)
    assert [result["document_id"] for result in results] == ["doc-security"]
