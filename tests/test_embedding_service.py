from types import SimpleNamespace
from typing import Any

import pytest

from app.services.embedding_service import EmbeddingService
from app.services.gemini import GeminiRequestError
from tests.fakes import FakeGeminiModels, make_fake_client

pytestmark = pytest.mark.anyio


class ShortResponseModels(FakeGeminiModels):
    """Returns one embedding fewer than requested."""

    async def embed_content(self, *, model: str, contents: list[Any], config: Any) -> SimpleNamespace:
        response = await super().embed_content(model=model, contents=contents, config=config)
        return SimpleNamespace(embeddings=response.embeddings[:-1])


def make_service(models: FakeGeminiModels) -> EmbeddingService:
    return EmbeddingService(client=make_fake_client(models), model="gemini-embedding-2", dimensions=768)


async def test_embed_query_uses_query_prefix_and_dimensions() -> None:
    models = FakeGeminiModels()

    vector = await make_service(models).embed_query("work trip refund")

    assert len(vector) == 768
    call = models.embed_calls[0]
    assert call["model"] == "gemini-embedding-2"
    assert call["contents"] == ["task: search result | query: work trip refund"]
    assert call["config"].output_dimensionality == 768


async def test_embed_documents_uses_title_prefix() -> None:
    models = FakeGeminiModels()

    vectors = await make_service(models).embed_documents(["a", "b"], title="travel.md")

    assert len(vectors) == 2
    assert models.embed_calls[0]["contents"] == ["title: travel.md | text: a", "title: travel.md | text: b"]


async def test_embed_documents_without_title_uses_none() -> None:
    models = FakeGeminiModels()

    await make_service(models).embed_documents(["a"])

    assert models.embed_calls[0]["contents"] == ["title: none | text: a"]


async def test_embed_documents_batches_requests() -> None:
    models = FakeGeminiModels()

    vectors = await make_service(models).embed_documents([f"t{i}" for i in range(250)])

    assert len(vectors) == 250
    assert [len(call["contents"]) for call in models.embed_calls] == [100, 100, 50]


async def test_embedding_count_mismatch_raises() -> None:
    with pytest.raises(GeminiRequestError):
        await make_service(ShortResponseModels()).embed_documents(["a", "b"])
