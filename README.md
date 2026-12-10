# semantic-search-mvp

`semantic-search-mvp` is a small local semantic search API for documents.

It lets you upload `.txt` and `.md` files, extracts their text, splits the text
into chunks, creates embeddings, stores metadata in SQLite, stores vectors in
Qdrant, and searches those chunks through a FastAPI API. It can also answer a
question with Google Gemini, grounded on the retrieved chunks. Both embeddings
(`gemini-embedding-2`) and answers (`gemini-3.5-flash`) use the Gemini API
through the official `google-genai` SDK.

The project is intentionally simple. It is meant to be easy to run, test, and
explain in a practical AI book.

## Architecture

```text
Client
  |
  | HTTP
  v
FastAPI routes
  |
  +--> SQLite repository -----> SQLite metadata database
  |
  +--> IngestionService
  |       |
  |       +--> DocumentLoader
  |       +--> WordChunker
  |       +--> EmbeddingService
  |       +--> VectorStore ----> Qdrant vectors
  |
  +--> RetrievalService
  |       |
  |       +--> EmbeddingService
  |       +--> VectorStore ----> Qdrant search
  |
  +--> RAGService
          |
          +--> RetrievalService
          +--> LLMService -----> Gemini API (generate_content)

EmbeddingService ----> Gemini API (embed_content)
```

## Requirements

- Python 3.12 or newer
- `uv`
- A Gemini API key from Google AI Studio (https://aistudio.google.com/apikey)
- Docker Compose or a Podman-compatible Compose command, **or** embedded Qdrant
  via `QDRANT_PATH` (no server needed)

## Setup

Install dependencies:

```bash
uv sync
```

Create `.env` and set your key:

```bash
cp .env.example .env
# then edit .env and set GEMINI_API_KEY=...
```

Start Qdrant:

```bash
docker compose up -d
```

If you use Podman Compose, run the equivalent command for your environment.
Without Docker, set `QDRANT_PATH=./data/qdrant` in `.env` and Qdrant will run
embedded inside the API process instead.

Run the API:

```bash
uv run uvicorn app.main:app --reload
```

The API will create the local `data/` directory, SQLite tables, and upload
directory automatically. It will also ensure that the Qdrant collection exists
at startup.

## Configuration

All values have defaults except `GEMINI_API_KEY`, which is required for
uploads, `/search`, and `/ask`. Copy `.env.example` to `.env` and edit the values.

Default values:

```text
DATABASE_URL=sqlite+aiosqlite:///./data/app.db
QDRANT_HOST=localhost
QDRANT_PORT=6333
QDRANT_PATH=            # empty = use QDRANT_HOST/PORT server
QDRANT_COLLECTION=documents
GEMINI_API_KEY=         # required
GEMINI_MODEL=gemini-3.5-flash
GEMINI_TIMEOUT_SECONDS=120
GEMINI_MAX_ATTEMPTS=3     # SDK retries with backoff on 429/5xx
EMBEDDING_MODEL=gemini-embedding-2
EMBEDDING_VECTOR_SIZE=768
UPLOAD_DIR=app/storage/uploaded_docs
```

`gemini-embedding-2` produces 3072-dimensional vectors by default; the app asks
for 768 via `output_dimensionality` (Gemini normalizes truncated vectors). If you
change `EMBEDDING_VECTOR_SIZE` or the embedding model, delete the Qdrant
collection (or use a new `QDRANT_COLLECTION`) and re-upload documents. The app
refuses to start if an existing collection has a different vector size.

## API Examples

Health check:

```bash
curl http://localhost:8000/health
```

Upload a document:

```bash
curl -X POST http://localhost:8000/documents/upload \
  -F "file=@example_documents/travel_policy.md"
```

List documents:

```bash
curl http://localhost:8000/documents
```

Get one document and its chunks:

```bash
curl http://localhost:8000/documents/<document_id>
```

Search:

```bash
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"query":"Can I get reimbursed for an international business trip?","top_k":5}'
```

Ask a grounded question with Gemini:

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"What should I do after a security incident?","top_k":5}'
```

Delete a document:

```bash
curl -X DELETE http://localhost:8000/documents/<document_id>
```

## Gemini

Uploads, `/search`, and `/ask` call the Gemini API with `GEMINI_API_KEY`.
`/search` only embeds the query; it never calls the generation model.

Error mapping for `/search` and `/ask`:

- `GEMINI_API_KEY` not set: HTTP 503
- Gemini unreachable, rate-limited (429), or overloaded (503): HTTP 503
- Request exceeds `GEMINI_TIMEOUT_SECONDS`: HTTP 504
- Other Gemini API errors (e.g. invalid key, bad request): HTTP 502

During upload, an embedding failure marks the document `failed` and returns 500.

## Ingestion Pipeline

When a file is uploaded:

1. The route saves the file under `app/storage/uploaded_docs/`.
2. A document row is created in SQLite with status `uploaded`.
3. `DocumentLoader` reads UTF-8 text from `.txt` or `.md`.
4. `WordChunker` splits text into ordered overlapping chunks.
5. `EmbeddingService` embeds chunks with Gemini (batches of 100, `title: <filename> | text: ...` prefix).
6. Chunk metadata is written to SQLite.
7. Vectors and payloads are upserted into Qdrant.
8. The document status is updated to `indexed`.

If ingestion fails, the document is marked `failed`. If vector indexing fails
after chunks were written, the SQLite chunks are removed.

## Query Pipeline

For `/search`:

1. The query is embedded with the same Gemini embedding model, using the
   `task: search result | query: ...` prefix.
2. Qdrant searches the vector collection with cosine similarity.
3. The API returns ranked chunks with scores and metadata.

For `/ask`:

1. `RAGService` uses `RetrievalService` to get relevant chunks.
2. The chunks are formatted into a grounded prompt.
3. `LLMService` calls Gemini `generate_content` with `GEMINI_MODEL`.
4. The response includes the answer and the source chunks.

## Quick start

See [`start-rag.md`](start-rag.md) for a step-by-step startup guide (in Spanish).

## Tests

Run the test suite:

```bash
uv run pytest
```

Unit tests use temporary SQLite databases and fakes for heavy services. They do
not require Qdrant or a Gemini API key; the Gemini client is replaced by fakes.

## Limitations

- Only `.txt` and `.md` files are supported.
- Indexing runs in the request path.
- There is no authentication or multi-user permission model.
- There is no frontend.
- There are no database migrations.
- The default SQLite database is local to one machine.

## Production Evolution

A production system could add background indexing, file type expansion, proper
migrations, authentication, observability, retry policies, richer deletion and
reindexing workflows, model version tracking, and stronger operational controls.
Those pieces are deliberately left out of this MVP so the core semantic search
flow stays clear.

