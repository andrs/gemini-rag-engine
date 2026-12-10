from google import genai
from google.genai import types

from app.services.gemini import GeminiRequestError, call_gemini

# gemini-embedding-2 has no task_type parameter: the task is expressed as a
# text prefix. Documents and queries use different (asymmetric) prefixes.
QUERY_TEMPLATE = "task: search result | query: {text}"
DOCUMENT_TEMPLATE = "title: {title} | text: {text}"


class EmbeddingService:
    batch_size = 100

    def __init__(self, client: genai.Client, model: str, dimensions: int):
        self.client = client
        self.model = model
        self.dimensions = dimensions

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self._embed([QUERY_TEMPLATE.format(text=text)])
        return vectors[0]

    async def embed_documents(self, texts: list[str], title: str | None = None) -> list[list[float]]:
        inputs = [DOCUMENT_TEMPLATE.format(title=title or "none", text=text) for text in texts]
        vectors: list[list[float]] = []
        # Batches run one after another to stay friendly to API rate limits.
        for start in range(0, len(inputs), self.batch_size):
            vectors.extend(await self._embed(inputs[start : start + self.batch_size]))
        return vectors

    async def _embed(self, inputs: list[str]) -> list[list[float]]:
        # gemini-embedding-2 is multimodal: a plain list of strings is merged into
        # ONE embedding. Wrapping each text in its own Content gives one vector each.
        contents = [types.Content(parts=[types.Part(text=text)]) for text in inputs]
        response = await call_gemini(
            self.client.aio.models.embed_content(
                model=self.model,
                contents=contents,
                config=types.EmbedContentConfig(output_dimensionality=self.dimensions),
            )
        )
        embeddings = response.embeddings or []
        if len(embeddings) != len(inputs):
            raise GeminiRequestError(f"Expected {len(inputs)} embeddings from Gemini, got {len(embeddings)}.")
        return [list(embedding.values or []) for embedding in embeddings]
