"""Offline stand-ins for the Gemini SDK client, shared by the tests."""

from types import SimpleNamespace
from typing import Any
from zlib import crc32


def bag_of_words_vector(text: str, dimensions: int) -> list[float]:
    """A tiny deterministic 'embedding': texts that share words get similar vectors."""
    vector = [0.0] * dimensions
    for word in text.lower().split():
        vector[crc32(word.strip(".,:;?!|").encode()) % dimensions] += 1.0
    return vector


class FakeGeminiModels:
    def __init__(self, *, answer: str | None = "fake answer", error: Exception | None = None):
        self.answer = answer
        self.error = error
        self.generate_calls: list[dict[str, Any]] = []
        self.embed_calls: list[dict[str, Any]] = []

    async def generate_content(self, *, model: str, contents: str) -> SimpleNamespace:
        self.generate_calls.append({"model": model, "contents": contents})
        if self.error is not None:
            raise self.error
        return SimpleNamespace(text=self.answer)

    async def embed_content(self, *, model: str, contents: list[Any], config: Any) -> SimpleNamespace:
        # The service sends one types.Content per text; record the plain strings.
        texts = [content.parts[0].text for content in contents]
        self.embed_calls.append({"model": model, "contents": texts, "config": config})
        if self.error is not None:
            raise self.error
        dimensions = config.output_dimensionality
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=bag_of_words_vector(text, dimensions)) for text in texts]
        )


def make_fake_client(models: FakeGeminiModels) -> Any:
    """Mimics genai.Client: the async API lives under client.aio.models."""
    return SimpleNamespace(aio=SimpleNamespace(models=models))
