# CLAUDE.md

This file gives Claude Code guidance for working in this folder.

## Project

`semantic-search-mvp` is the companion code for **Chapter 7, "Semantic Search Engine with RAG"**, of the Applied AI with LLMs book. It's a small local FastAPI service that:

- ingests `.txt` and `.md` files,
- chunks and embeds them with Gemini (`gemini-embedding-2`, 768 dims),
- stores metadata in SQLite and vectors in Qdrant,
- serves semantic search (`/search`) and grounded RAG answers (`/ask`) through Gemini (`gemini-3.5-flash`), using the official `google-genai` SDK.

This is teaching code. **Keep it simple and readable.** Each part should be easy to explain in a book. Don't add frameworks such as LangChain or LlamaIndex, background workers, auth, or migrations unless asked. The README's "Limitations" section lists the scope cuts that were made on purpose.

> Note: the book chapter text describes Ollama + sentence-transformers. This folder is the Gemini port: both embeddings and generation go through the Gemini API. Ollama and sentence-transformers are no longer dependencies.

**Scope rule:** all changes go inside this folder (`rag_with_gemini/`). Don't edit sibling chapter folders in the repo.

## Commands

```bash
uv sync                                   # install deps (Python >= 3.12)
cp .env.example .env                      # then set GEMINI_API_KEY (never commit .env)
docker compose up -d                      # start Qdrant v1.12.6 on :6333
# or, without Docker: set QDRANT_PATH=./data/qdrant for embedded Qdrant
uv run uvicorn app.main:app --reload      # run API on :8000 (Swagger at /docs)
uv run pytest                             # run all tests (offline)
uv run ruff check app tests && uv run mypy app   # lint + types (keep both clean)
uv run pytest tests/test_chunker.py -k overlap   # run a single file / test
```

Unit tests need **no** Qdrant or Gemini key. They use in-memory or temp SQLite and fake Gemini clients (`SimpleNamespace(models=Fake...)`). Keep it that way: never make a test call the real Gemini API.

## Architecture

The whole request path is **async**: async routes, `AsyncSession` (SQLAlchemy + aiosqlite), `AsyncQdrantClient`, and the Gemini SDK's `client.aio.models.*`. Never call blocking code from a route. Wrap file I/O with `asyncio.to_thread`. Tests are async too (`pytestmark = pytest.mark.anyio`, backend set in `tests/conftest.py`).

Layers, from the outside in:

- `app/main.py`: FastAPI app. The `lifespan` hook creates the upload dir, creates the SQLite tables (`create_all`, no migrations), and ensures the Qdrant collection exists. **This means the API won't start unless Qdrant is reachable.**
- `app/api/`: HTTP boundary only. Routes validate input and call services. `errors.py` maps every `GeminiError` to 502/503/504 through one exception handler, so routes don't repeat try/except blocks. Keep business logic out of routes.
  - `dependencies.py` is the composition root. Settings, engine, session factory, the Gemini client, and `VectorStore` are `@lru_cache` singletons. Repositories and services are built per request. `get_gemini_client()` raises `GeminiUnavailableError` (→ 503) if `GEMINI_API_KEY` is unset. The key is a `SecretStr`. `Annotated` aliases (`RepositoryDep`, `SettingsDep`, …) are defined there.
- `app/core/`: `config.py` (pydantic-settings, reads `.env`, all defaults work without it) and `database.py` (SQLAlchemy engine; SQLite gets `check_same_thread=False` and `PRAGMA foreign_keys=ON`).
- `app/db/`: `models.py` defines `Document` and `DocumentChunk` (cascade delete). `repositories.py` holds `DocumentRepository`, which **commits inside each method**.
- `app/schemas/`: Pydantic request/response models. `top_k` is bounded to 1–50.
- `app/services/`:
  - `DocumentLoader`: reads UTF-8 `.txt`/`.md` and raises `ValueError` if the file is empty or unsupported.
  - `WordChunker`: whitespace word chunks, default `chunk_size=100`, `overlap=20`.
  - `gemini.py`: `create_gemini_client()` (timeout plus SDK retry with backoff on 408/429/5xx), and `call_gemini(awaitable)`, which maps SDK/httpx failures to `GeminiTimeoutError` / `GeminiUnavailableError` (connection, 429, 503) / `GeminiRequestError` (other API errors). All inherit from `GeminiError`.
  - `EmbeddingService`: `embed_documents(texts, title)` and `embed_query(text)`. `gemini-embedding-2` has no `task_type`, so it uses the prefixes `title: … | text: …` for documents and `task: search result | query: …` for queries. It sends batches of 100 and checks the returned count.
  - `VectorStore`: Qdrant wrapper using `query_points()` (Query API, Qdrant ≥ 1.10) with cosine distance. Accepts an injected `client` for tests, or `path` for embedded mode (`QDRANT_PATH`). `ensure_collection()` refuses to start if an existing collection's vector size doesn't match.
  - `IngestionService`: load → chunk → embed → save SQLite chunks → upsert to Qdrant → status `indexed`.
  - `RetrievalService`: embeds the query and runs a vector search. Shared by `/search` and `/ask`.
  - `RAGService`: builds the grounded prompt from retrieved chunks and calls `LLMService`.
  - `LLMService`: Gemini `client.models.generate_content`. It returns a fallback string if the answer is empty or blocked.

## Invariants to preserve

- **The SQLite chunk id is the Qdrant point id** (`DocumentChunk.qdrant_point_id == DocumentChunk.id`, a UUID string). The Qdrant payload holds `document_id`, `chunk_id`, `filename`, `chunk_index`, and `text`. Deletion filters on `document_id`.
- Document status is the `DocumentStatus` StrEnum: `uploaded` → `indexed` | `failed`. If the Qdrant upsert fails after the chunks were written, the SQLite chunks get deleted and the document is marked `failed`.
- Uploaded files are saved as `{upload_dir}/{document_id}_{filename}`. `DELETE` removes the Qdrant vectors, then the SQLite rows (chunks cascade), then the file.
- `/search` must never call the generation model. It only needs Gemini for the query embedding.
- Documents and queries must use the same embedding model. `EMBEDDING_VECTOR_SIZE` (768) is sent as `output_dimensionality` and must match the Qdrant collection. If you change either one, recreate the collection.
- Error mapping in `/ask` and `/search`: `GeminiUnavailableError` → 503, `GeminiTimeoutError` → 504, `GeminiRequestError` → 502, anything else → 500. Empty query/question → 400. Unsupported file type or empty document → 400.
- Keep the Qdrant server (`docker-compose.yml`, v1.12.6) and `qdrant-client==1.12.2` on the same minor line. Update both together.

## Conventions

- Python 3.12 typing (`X | None`, `list[...]`). Use `Annotated[..., Depends(...)]` for DI.
- Use `uv` for everything, and update `uv.lock` by running `uv add` / `uv sync` rather than editing it by hand.
- API tests (`tests/test_api.py`) drive the real app through `httpx.ASGITransport` with dependency overrides: temp SQLite, in-memory Qdrant (`AsyncQdrantClient(":memory:")`), and the fake Gemini client in `tests/fakes.py`. Follow that pattern for new tests.
- If you change endpoints, config keys, or pipeline behavior, update `README.md` and `.env.example` too, since they're the reader-facing docs.
- Never hard-code or log the API key. It lives only in `.env`.
- Runtime artifacts are gitignored (`data/*.db`, `app/storage/uploaded_docs/*`, `.env`, `qdrant_data/`). Don't commit them.
- `example_documents/` holds the sample corpus used in the chapter (travel, security, engineering policies).
