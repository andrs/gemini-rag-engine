"""End-to-end API tests: real routes, SQLite, and in-memory Qdrant; only Gemini is faked."""

from collections.abc import AsyncGenerator
from pathlib import Path

import httpx
import pytest
from google.genai import errors
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_db_session, get_gemini_client, get_vector_store
from app.core.config import Settings, get_settings
from app.main import app
from app.services.gemini import GeminiUnavailableError
from app.services.vector_store import VectorStore
from tests.fakes import FakeGeminiModels, make_fake_client

pytestmark = pytest.mark.anyio

TRAVEL_TEXT = "Employees can get reimbursed for an international business trip after manager approval."
SECURITY_TEXT = "After a security incident, report it to the security team within one hour."


@pytest.fixture
def gemini_models() -> FakeGeminiModels:
    return FakeGeminiModels(answer="Report it within one hour (security_policy.md).")


@pytest.fixture
async def client(
    tmp_path: Path,
    session_factory: async_sessionmaker[AsyncSession],
    gemini_models: FakeGeminiModels,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    settings = Settings(_env_file=None, upload_dir=tmp_path / "uploads", embedding_vector_size=128)
    vector_store = VectorStore(
        host="unused",
        port=0,
        collection_name="documents",
        vector_size=settings.embedding_vector_size,
        client=AsyncQdrantClient(":memory:"),
    )
    await vector_store.ensure_collection()

    async def override_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db_session] = override_session
    app.dependency_overrides[get_vector_store] = lambda: vector_store
    app.dependency_overrides[get_gemini_client] = lambda: make_fake_client(gemini_models)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client

    app.dependency_overrides.clear()
    await vector_store.close()


async def upload(client: httpx.AsyncClient, filename: str, text: str) -> httpx.Response:
    return await client.post("/documents/upload", files={"file": (filename, text.encode(), "text/markdown")})


async def test_health(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_documents_with_empty_database(client: httpx.AsyncClient) -> None:
    response = await client.get("/documents")
    assert response.json() == []


async def test_upload_indexes_document(client: httpx.AsyncClient, tmp_path: Path) -> None:
    response = await upload(client, "travel_policy.md", TRAVEL_TEXT)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "indexed"
    assert body["chunks_indexed"] == 1

    detail = (await client.get(f"/documents/{body['document_id']}")).json()
    assert detail["status"] == "indexed"
    assert [chunk["text"] for chunk in detail["chunks"]] == [TRAVEL_TEXT]
    assert Path(detail["file_path"]).read_text() == TRAVEL_TEXT


async def test_upload_strips_directories_from_filename(client: httpx.AsyncClient, tmp_path: Path) -> None:
    response = await upload(client, "../../evil.md", TRAVEL_TEXT)

    assert response.status_code == 201
    assert response.json()["filename"] == "evil.md"
    assert [path.parent for path in tmp_path.rglob("*evil.md")] == [tmp_path / "uploads"]


async def test_unsupported_file_upload(client: httpx.AsyncClient) -> None:
    response = await upload(client, "paper.pdf", "data")

    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]
    assert (await client.get("/documents")).json() == []


async def test_empty_document_is_rejected_and_marked_failed(client: httpx.AsyncClient) -> None:
    response = await upload(client, "empty.md", "   \n")

    assert response.status_code == 400
    documents = (await client.get("/documents")).json()
    assert [document["status"] for document in documents] == ["failed"]


async def test_upload_when_gemini_fails_returns_bad_gateway_and_marks_failed(
    client: httpx.AsyncClient,
    gemini_models: FakeGeminiModels,
) -> None:
    gemini_models.error = errors.APIError(401, {"error": {"code": 401, "message": "bad key"}})

    response = await upload(client, "travel_policy.md", TRAVEL_TEXT)

    assert response.status_code == 502
    documents = (await client.get("/documents")).json()
    assert [document["status"] for document in documents] == ["failed"]


async def test_search_ranks_the_matching_document_first(client: httpx.AsyncClient) -> None:
    await upload(client, "travel_policy.md", TRAVEL_TEXT)
    await upload(client, "security_policy.md", SECURITY_TEXT)

    response = await client.post("/search", json={"query": "international business trip reimbursed", "top_k": 2})

    assert response.status_code == 200
    results = response.json()["results"]
    assert [result["filename"] for result in results] == ["travel_policy.md", "security_policy.md"]
    assert results[0]["text"] == TRAVEL_TEXT


async def test_search_does_not_call_the_generation_model(
    client: httpx.AsyncClient,
    gemini_models: FakeGeminiModels,
) -> None:
    await upload(client, "travel_policy.md", TRAVEL_TEXT)
    await client.post("/search", json={"query": "trip"})
    assert gemini_models.generate_calls == []


@pytest.mark.parametrize(
    ("path", "payload"),
    [("/search", {"query": "   "}), ("/ask", {"question": "   "})],
)
async def test_blank_input_is_rejected(client: httpx.AsyncClient, path: str, payload: dict[str, str]) -> None:
    assert (await client.post(path, json=payload)).status_code == 400


async def test_top_k_out_of_range_is_rejected(client: httpx.AsyncClient) -> None:
    assert (await client.post("/search", json={"query": "trip", "top_k": 0})).status_code == 422


async def test_ask_returns_answer_with_sources_and_grounded_prompt(
    client: httpx.AsyncClient,
    gemini_models: FakeGeminiModels,
) -> None:
    await upload(client, "security_policy.md", SECURITY_TEXT)

    response = await client.post("/ask", json={"question": "What should I do after a security incident?"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Report it within one hour (security_policy.md)."
    assert [source["filename"] for source in body["sources"]] == ["security_policy.md"]
    prompt = gemini_models.generate_calls[0]["contents"]
    assert SECURITY_TEXT in prompt
    assert "Source: security_policy.md chunk 0" in prompt


async def test_ask_without_documents_skips_the_model(
    client: httpx.AsyncClient,
    gemini_models: FakeGeminiModels,
) -> None:
    response = await client.post("/ask", json={"question": "Anything?"})

    assert response.status_code == 200
    assert response.json() == {"answer": "There is not enough context to answer this question.", "sources": []}
    assert gemini_models.generate_calls == []


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (httpx.ReadTimeout("slow"), 504),
        (httpx.ConnectError("offline"), 503),
        (errors.APIError(429, {"error": {"code": 429, "message": "quota"}}), 503),
        (errors.APIError(401, {"error": {"code": 401, "message": "bad key"}}), 502),
    ],
)
async def test_gemini_errors_map_to_gateway_statuses(
    client: httpx.AsyncClient,
    gemini_models: FakeGeminiModels,
    error: Exception,
    expected_status: int,
) -> None:
    gemini_models.error = error

    response = await client.post("/search", json={"query": "trip"})

    assert response.status_code == expected_status
    assert response.json()["detail"]


async def test_missing_api_key_returns_service_unavailable(client: httpx.AsyncClient) -> None:
    def no_key() -> None:
        raise GeminiUnavailableError("GEMINI_API_KEY is not configured.")

    app.dependency_overrides[get_gemini_client] = no_key

    response = await client.post("/search", json={"query": "trip"})

    assert response.status_code == 503
    assert response.json() == {"detail": "GEMINI_API_KEY is not configured."}


async def test_delete_removes_metadata_vectors_and_file(client: httpx.AsyncClient) -> None:
    document_id = (await upload(client, "travel_policy.md", TRAVEL_TEXT)).json()["document_id"]
    file_path = Path((await client.get(f"/documents/{document_id}")).json()["file_path"])

    response = await client.delete(f"/documents/{document_id}")

    assert response.status_code == 204
    assert (await client.get(f"/documents/{document_id}")).status_code == 404
    assert not file_path.exists()
    assert (await client.post("/search", json={"query": "business trip"})).json()["results"] == []


async def test_delete_missing_document_returns_not_found(client: httpx.AsyncClient) -> None:
    assert (await client.delete("/documents/missing")).status_code == 404
