<div align="center">

# 🔎 Semantic Search & RAG with Gemini

**Upload documents, search them by meaning, and get answers grounded in your own text.**

A small, async FastAPI service that indexes `.txt` and `.md` files with Gemini embeddings, stores vectors in Qdrant, and answers questions with `gemini-3.5-flash`, always showing the sources behind each answer.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![Gemini](https://img.shields.io/badge/Google_Gemini-google--genai-4285F4?logo=googlegemini&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-1.12.6-DC244C?logo=qdrant&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy_2.x-003B57?logo=sqlite&logoColor=white)
![uv](https://img.shields.io/badge/uv-package_manager-DE5FE9?logo=uv&logoColor=white)
![Tests](https://img.shields.io/badge/tests-68_passing-brightgreen?logo=pytest&logoColor=white)
![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)
![mypy](https://img.shields.io/badge/types-mypy-2A6DB2)

</div>

---

## 📑 Table of Contents

- [✨ Key Features](#-key-features)
- [🏗️ Architecture Overview](#️-architecture-overview)
- [📋 Prerequisites](#-prerequisites)
- [🚀 Quick Start](#-quick-start)
- [🧪 Testing the API](#-testing-the-api)
- [⚙️ Configuration](#️-configuration)
- [🛡️ Error Handling](#️-error-handling)
- [✅ Running the Test Suite](#-running-the-test-suite)
- [📁 Repository Structure](#-repository-structure)
- [🚧 Limitations](#-limitations)
- [🤝 Contributing](#-contributing)
- [📄 License](#-license)

---

## ✨ Key Features

- 🔍 **Semantic search**: finds chunks by meaning, not keywords ("get money back for a work trip" finds "business travel reimbursement").
- 💬 **Grounded answers (RAG)**: Gemini answers *only* from retrieved chunks and says "I don't know" when the documents don't contain the answer.
- 📎 **Always cites sources**: every `/ask` response includes the chunks, scores and filenames behind the answer.
- ⚡ **Fully async**: async routes, async SQLAlchemy (`aiosqlite`), async Qdrant client and the Gemini SDK's async API.
- 🧱 **Clean layers**: routes handle HTTP only, services hold the logic, repositories handle SQLite, and one class wraps Qdrant.
- 🛡️ **Resilient Gemini calls**: timeouts, automatic retries with backoff, and one place that maps failures to `502 / 503 / 504`.
- 🔒 **Secret-safe**: the API key is a `SecretStr`, lives only in `.env`, and never appears in logs.
- 🐳 **Docker optional**: run Qdrant as a container *or* embedded inside the app with one setting.
- 🧪 **68 offline tests**: no API key, network or Qdrant server needed.

---

## 🏗️ Architecture Overview

FastAPI contains no business logic. Routes validate input and delegate to services. **SQLite** stores document metadata, **Qdrant** stores vectors, and **Gemini** creates embeddings and writes answers. `/search` never calls the generation model.

```mermaid
flowchart LR
    U["👤 Client<br/>curl / Swagger UI"] -->|HTTP| API["⚡ FastAPI routes<br/>/documents /search /ask"]

    API --> ING["📥 IngestionService"]
    API --> RET["🔎 RetrievalService"]
    API --> RAG["💬 RAGService"]

    ING --> LOAD["DocumentLoader"]
    ING --> CHUNK["WordChunker"]
    ING --> EMB["EmbeddingService"]
    ING --> REPO[("🗄️ SQLite<br/>documents + chunks")]
    ING --> VS[("🧭 Qdrant<br/>vectors")]

    RET --> EMB
    RET --> VS
    RAG --> RET
    RAG --> LLM["LLMService"]

    EMB -->|embed_content| G["✨ Gemini API<br/>gemini-embedding-2"]
    LLM -->|generate_content| G2["✨ Gemini API<br/>gemini-3.5-flash"]
```

### 📥 Upload flow

```mermaid
sequenceDiagram
    actor User
    participant API as FastAPI
    participant DB as SQLite
    participant G as Gemini
    participant Q as Qdrant

    User->>API: POST /documents/upload (.txt / .md)
    API->>DB: create document (status: uploaded)
    API->>API: save file, read text, split into chunks
    API->>G: embed chunks (batches of 100)
    G-->>API: 768-dim vectors
    API->>DB: store chunk metadata
    API->>Q: upsert vectors
    API->>DB: status = indexed
    API-->>User: 201 Created (chunks_indexed)
```

### 💬 Ask flow

```mermaid
sequenceDiagram
    actor User
    participant API as FastAPI
    participant G as Gemini
    participant Q as Qdrant

    User->>API: POST /ask {"question": "..."}
    API->>G: embed question
    G-->>API: query vector
    API->>Q: nearest chunks (cosine)
    Q-->>API: top_k chunks + scores
    API->>G: grounded prompt (context + question)
    G-->>API: answer
    API-->>User: answer + source chunks
```

> 💡 **Tip:** `/search` returns only the retrieved chunks. When an answer looks wrong, check `/search` first: if the wrong chunks come back, the problem is retrieval, not the model.

---

## 📋 Prerequisites

| Requirement | Why | Notes |
| :--- | :--- | :--- |
| 🐍 **Python 3.12** | Runtime | Installed automatically by `uv` (pinned in `.python-version`) |
| 📦 **[uv](https://docs.astral.sh/uv/)** | Dependencies and commands | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| 🔑 **Gemini API key** | Embeddings and answers | Create one at [Google AI Studio](https://aistudio.google.com/apikey) |
| 🐳 **Docker** *(optional)* | Run Qdrant as a server | Not needed if you use embedded Qdrant |

---

## 🚀 Quick Start

### 1️⃣ Clone the repository

```bash
git clone https://github.com/Apress/Applied-AI-with-LLMs.git
cd Applied-AI-with-LLMs/rag_with_gemini
```

### 2️⃣ Install dependencies

```bash
uv sync
```

### 3️⃣ Configure your environment

```bash
cp .env.example .env
```

Edit `.env` and set your key:

```bash
GEMINI_API_KEY=your_key_here
```

> 🔒 **Security:** `.env` is gitignored. Never paste your key into code, issues, pull requests or chat. If it leaks, revoke it in AI Studio and create a new one.

### 4️⃣ Choose how to run Qdrant

<table>
<tr>
<th>🅰️ Embedded (no Docker)</th>
<th>🅱️ Server with Docker Compose</th>
</tr>
<tr>
<td>

Add this to `.env`:

```bash
QDRANT_PATH=./data/qdrant
```

Qdrant runs inside the API process and stores vectors in that folder.

</td>
<td>

Leave `QDRANT_PATH` empty and run:

```bash
docker compose up -d
```

Qdrant listens on `localhost:6333`.

</td>
</tr>
</table>

> ⚠️ **Note:** embedded mode allows only **one process** at a time, so don't use several uvicorn workers with it.

### 5️⃣ Start the API

```bash
uv run uvicorn app.main:app --reload
```

On startup the app creates the SQLite tables, the upload folder and the Qdrant collection.

| URL | What you get |
| :--- | :--- |
| http://localhost:8000/docs | 📘 Interactive Swagger UI |
| http://localhost:8000/health | ❤️ Health check |

> 🇪🇸 ¿Prefieres la guía en español? Consulta [`start-rag.md`](start-rag.md).

---

## 🧪 Testing the API

Run these in a second terminal while the API is running. You can also try every call in the Swagger UI at `/docs`.

| Endpoint | Purpose |
| :--- | :--- |
| `GET /health` | API health check |
| `POST /documents/upload` | Save, chunk, embed and index a `.txt` or `.md` file |
| `GET /documents` | List documents and their status |
| `GET /documents/{id}` | One document with its chunk metadata |
| `DELETE /documents/{id}` | Delete metadata, vectors and the file |
| `POST /search` | Return the most relevant chunks for a query |
| `POST /ask` | Retrieve chunks and answer with Gemini |

**1. Upload the sample documents**

```bash
for f in travel_policy security_policy engineering_guidelines; do
  curl -X POST http://localhost:8000/documents/upload \
    -F "file=@example_documents/$f.md"
done
```

```json
{"document_id": "e4c3f9af-...", "filename": "travel_policy.md", "chunks_indexed": 1, "status": "indexed"}
```

**2. Search by meaning**

```bash
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"query": "get money back for a work trip", "top_k": 3}'
```

```text
0.741  travel_policy.md          <- best match, despite sharing almost no words
0.563  security_policy.md
0.530  engineering_guidelines.md
```

**3. Ask a grounded question**

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What should I do after a security incident?", "top_k": 3}'
```

```json
{
  "answer": "Report it as soon as it is discovered, notify the security team, preserve evidence, and avoid changing affected systems... Source: security_policy.md chunk 0",
  "sources": [{ "filename": "security_policy.md", "chunk_index": 0, "score": 0.745, "text": "..." }]
}
```

**4. Delete a document**

```bash
curl -X DELETE http://localhost:8000/documents/<document_id>   # 204 No Content
```

> 💡 **Tip:** ask something the documents don't cover, such as "What is the capital of Australia?". The model should answer that it doesn't know instead of using its own knowledge. Full results from a live run are in [`results.md`](results.md).

---

## ⚙️ Configuration

All settings are environment variables (or `.env` entries) read by `pydantic-settings`. Only `GEMINI_API_KEY` is required.

| Variable | Default | Description |
| :--- | :--- | :--- |
| 🔑 `GEMINI_API_KEY` | *(none)* | **Required.** Gemini API key. |
| 🤖 `GEMINI_MODEL` | `gemini-3.5-flash` | Model that writes `/ask` answers. |
| ⏱️ `GEMINI_TIMEOUT_SECONDS` | `120` | Maximum wait per Gemini call. |
| 🔁 `GEMINI_MAX_ATTEMPTS` | `3` | Attempts with backoff on 408 / 429 / 5xx. |
| 🧮 `EMBEDDING_MODEL` | `gemini-embedding-2` | Embedding model. |
| 📐 `EMBEDDING_VECTOR_SIZE` | `768` | Vector size (128 to 3072). Must match the Qdrant collection. |
| 🧭 `QDRANT_PATH` | *(empty)* | If set, run Qdrant embedded at this path. |
| 🌐 `QDRANT_HOST` / `QDRANT_PORT` | `localhost` / `6333` | Qdrant server (when `QDRANT_PATH` is empty). |
| 🗂️ `QDRANT_COLLECTION` | `documents` | Collection name. |
| 🗄️ `DATABASE_URL` | `sqlite+aiosqlite:///./data/app.db` | Metadata database. |
| 📤 `UPLOAD_DIR` | `app/storage/uploaded_docs` | Where uploaded files are stored. |

> ⚠️ **Changing the embedding model or `EMBEDDING_VECTOR_SIZE`?** Existing vectors become incompatible. The app refuses to start if the stored collection has a different size. Delete the collection or set a new `QDRANT_COLLECTION`, then re-upload your documents.

---

## 🛡️ Error Handling

Gemini failures are translated in one place (`app/api/errors.py`), so every route behaves the same way.

| Situation | HTTP status |
| :--- | :--- |
| `GEMINI_API_KEY` not set | `503` |
| Gemini unreachable, rate limited (429) or overloaded (503) | `503` |
| Gemini did not answer within the timeout | `504` |
| Other Gemini errors (invalid key, bad request) | `502` |
| Empty query or question, unsupported file type, empty document | `400` |
| Document not found | `404` |
| `top_k` outside 1 to 50 | `422` |

During upload, a failure at any step marks the document `failed`. If saving to Qdrant fails after the chunks were stored, the SQLite chunks are removed so the two stores stay consistent.

---

## ✅ Running the Test Suite

The 68 tests are **offline**. They use a fake Gemini client, temporary SQLite and in-memory Qdrant, so they need no API key, Docker or network and use no quota.

```bash
uv run pytest                          # all tests
uv run pytest tests/test_api.py -v     # one file, verbose
uv run pytest -k "search"              # filter by name
```

Code quality checks (both should report no problems):

```bash
uv run ruff check app tests            # lint
uv run mypy app                        # static types
```

> 💡 **Tip:** `tests/test_api.py` drives the real app end to end through `httpx.ASGITransport`, so it's the best example to copy when adding tests.

---

## 📁 Repository Structure

```text
rag_with_gemini/
├── app/
│   ├── main.py                  # FastAPI app and startup/shutdown
│   ├── api/
│   │   ├── dependencies.py      # dependency wiring (settings, clients, services)
│   │   ├── errors.py            # Gemini errors -> 502 / 503 / 504
│   │   ├── documents.py         # upload, list, detail, delete
│   │   ├── search.py            # POST /search
│   │   └── ask.py               # POST /ask
│   ├── core/
│   │   ├── config.py            # settings from environment
│   │   └── database.py          # async SQLAlchemy engine and sessions
│   ├── db/
│   │   ├── models.py            # Document, DocumentChunk, DocumentStatus
│   │   └── repositories.py      # DocumentRepository
│   ├── schemas/                 # Pydantic request/response models
│   ├── services/
│   │   ├── gemini.py            # Gemini client, retries, error mapping
│   │   ├── embedding_service.py # document and query embeddings
│   │   ├── llm_service.py       # answer generation
│   │   ├── chunker.py           # word-based chunking with overlap
│   │   ├── document_loader.py   # .txt / .md reader
│   │   ├── ingestion_service.py # load -> chunk -> embed -> store
│   │   ├── retrieval_service.py # query -> embedding -> Qdrant search
│   │   ├── rag_service.py       # grounded prompt + answer
│   │   └── vector_store.py      # Qdrant wrapper
│   └── storage/uploaded_docs/   # uploaded files (gitignored)
├── data/                        # SQLite DB and embedded Qdrant (gitignored)
├── example_documents/           # sample corpus for testing
├── tests/                       # 68 offline tests (fakes in tests/fakes.py)
├── docker-compose.yml           # optional Qdrant server
├── pyproject.toml               # dependencies, ruff and mypy config
├── start-rag.md                 # startup guide (Spanish)
├── results.md                   # recorded test results
├── CLAUDE.md                    # guidance for AI coding assistants
└── .env.example                 # configuration template
```

---

## 🚧 Limitations

> 🎯 **The MVP is intentionally incomplete.** These limitations are **design boundaries, not accidental omissions**. Each one was left out on purpose so the core flow (ingest → embed → retrieve → answer) stays easy to read and explain. Adding every production feature now would hide that core lesson.

Each limitation below says what it means in practice and how a production system would address it.

### 📥 Ingestion

**📄 Only text and Markdown files are supported**
- **In practice:** uploads must be `.txt` or `.md` and valid UTF-8. PDF, Word, HTML and scanned images are rejected with `400`. Markdown is read as plain text, so headings and lists are not used for structure.
- **➡️ Production path:** add parsers per format (PDF text extraction, OCR for scans, Office documents) behind `DocumentLoader`, the only class that would need to change.

**⏳ Indexing runs inside the upload request**
- **In practice:** `POST /documents/upload` waits until every chunk is embedded and stored. Large files mean slow responses and a risk of client timeouts. There is also no upload size limit: the whole file is read into memory.
- **➡️ Production path:** return `202 Accepted` right away and index in a background worker (task queue), with a status the client can poll. Enforce a maximum file size.

### 🔗 Data consistency

**🧩 SQLite and Qdrant are coordinated by application code, not a distributed transaction**
- **In practice:** consistency relies on careful ordering and compensation. Embeddings are created before anything is written, and SQLite chunks are removed if the Qdrant write fails. If the process crashes between the two writes, a document can be left half-indexed in the `uploaded` state.
- **➡️ Production path:** an outbox pattern or idempotent retryable jobs, plus a periodic reconciliation task. Chunk ids are shared between SQLite and Qdrant, so comparing the two stores is straightforward.

### 🔒 Security

**🔓 No authentication, authorization, or per-user document isolation**
- **In practice:** anyone who can reach the API can upload, read, search and delete **every** document. All documents live in one shared Qdrant collection.
- **➡️ Production path:** authentication (OAuth2 / API keys), per-user or per-tenant ownership in SQLite, and an owner filter on every Qdrant query.

> ⚠️ **Keep it local.** By default uvicorn listens only on `127.0.0.1`. Don't expose this API to a network without adding authentication first.

### 🔎 Retrieval quality

**🔤 No hybrid lexical plus semantic search**
- **In practice:** search matches meaning, not exact words. It handles paraphrases well, but can miss exact identifiers such as error codes, invoice numbers, function names or rare proper nouns.
- **➡️ Production path:** combine keyword search (BM25) with vector search and merge the rankings (for example, reciprocal rank fusion). Qdrant supports sparse vectors for this.

**🏅 No reranker for improving the ordering of retrieved chunks**
- **In practice:** results are ordered only by cosine similarity between vectors. There is also no minimum score, so Qdrant always returns the closest chunks, even when none of them is relevant.
- **➡️ Production path:** retrieve a wider candidate set, then reorder it with a reranker model that reads the question and each chunk together. Add a calibrated score threshold to drop weak matches.

### 🧬 Embedding model lifecycle

**🏷️ No model version tracking for embeddings**
- **In practice:** vectors don't record which model produced them. The app refuses to start if the vector **size** changes, but if you switch to a different model with the **same** size (768), old and new vectors would be mixed silently and search quality would degrade without any warning.
- **➡️ Production path:** store the model name and version with each collection or vector, and check it at startup and at query time.

**🔄 No reindexing workflow when the embedding model changes**
- **In practice:** changing `EMBEDDING_MODEL` or `EMBEDDING_VECTOR_SIZE` means deleting the collection (or using a new `QDRANT_COLLECTION`) and uploading every document again by hand.
- **➡️ Production path:** a reindex job that rebuilds vectors into a new collection from the stored files, then switches traffic with a collection alias, with no downtime.

### 🖥️ User experience and operations

**🙈 No UI**
- **In practice:** you interact through the Swagger UI at `/docs` or with `curl`.
- **➡️ Production path:** a web frontend with upload, search, chat-style questions and clickable sources.

**📉 No observability beyond basic logging**
- **In practice:** logs go to the console. Gemini errors and unexpected ingestion failures are logged, but there are no metrics, tracing, request ids, or tracking of latency, token usage and cost.
- **➡️ Production path:** structured logs, metrics (latency, error rate, Gemini usage), distributed tracing, and dashboards with alerts.

### 🧱 Other boundaries

- **🗃️ No database migrations.** Tables are created at startup; schema changes need a migration tool such as Alembic.
- **💾 Single machine.** SQLite and embedded Qdrant are local files. Embedded Qdrant also allows only one process at a time.
- **🌐 Documents leave your machine.** Every upload, search and answer calls the Gemini API, which uses quota and sends text to Google. Keep this in mind for confidential data.

> 💡 **Tip:** these boundaries make good exercises. Each "Production path" above is a self-contained improvement that can be added without redesigning the rest of the application.

---

## 🤝 Contributing

Contributions that fix bugs, restore broken examples, correct typos or improve clarity are welcome. Please read the repository's [Contribution guide](../Contribution.md) first.

1. 🍴 Fork the repository and create a branch (`git checkout -b my_code_contribution`).
2. 🧪 Run `uv run pytest`, `uv run ruff check app tests` and `uv run mypy app` and make sure all pass.
3. 📝 Commit with a clear message describing the change.
4. 🔀 Open a pull request.

> 🔒 **Never include API keys, tokens or `.env` files in a pull request.**

---

## 📄 License

This project does not currently include a `LICENSE` file. See the [Contribution guide](../Contribution.md) for the terms on forking and contributing.

---

## ⭐ Support

Did this project help you learn something new? 🎓 If you found the idea useful and enjoyed it, a star on the repo would make my day! 🌟🙏 It's a small gesture that helps others discover it, and it keeps me motivated to build more. 🚀😊

---

<div align="center">

Built with ❤️ using FastAPI, Qdrant and Google Gemini

</div>
