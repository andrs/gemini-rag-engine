# Test Results: Gemini migration of semantic-search-mvp

Date: 2026-12-10

This file records what was verified after migrating the project from Ollama + sentence-transformers to the Gemini API (`google-genai` 3.9.0), and after refactoring it to be fully async.

## Setup used

| Item | Value |
| :--- | :--- |
| Python | 3.12.16 (pinned in `.python-version`) |
| Generation model | `gemini-3.5-flash` |
| Embedding model | `gemini-embedding-2`, 768 dimensions |
| Qdrant | Embedded mode (`QDRANT_PATH=./data/qdrant`), no Docker |
| Database | SQLite via `aiosqlite` |
| API key | Read from `.env` (gitignored); not recorded here |

## 1. Offline checks

These need no API key, no network and no Qdrant server.

| Check | Command | Result |
| :--- | :--- | :--- |
| Unit and API tests | `uv run pytest` | 68 passed |
| Lint | `uv run ruff check app tests` | No issues |
| Types | `uv run mypy app` | No issues (28 source files) |
| Startup without a key | Start the app with an empty `GEMINI_API_KEY` | App starts; `/search` and `/ask` return 503 `GEMINI_API_KEY is not configured.` |

## 2. Live endpoint tests (real Gemini API)

The API ran locally on port 8000. All requests were made with `curl`.

### Health and documents

| Endpoint | Request | Result |
| :--- | :--- | :--- |
| `GET /health` | n/a | `{"status":"ok"}` |
| `POST /documents/upload` | `travel_policy.md` | 201, `indexed`, 1 chunk |
| `POST /documents/upload` | `security_policy.md` | 201, `indexed`, 1 chunk |
| `POST /documents/upload` | `engineering_guidelines.md` | 201, `indexed`, 1 chunk |
| `GET /documents` | n/a | 3 documents, all `indexed` |
| `GET /documents/{id}` | travel policy | `indexed`, 1 chunk with the original text |

### Semantic search (`POST /search`)

| Query | Top results (score) |
| :--- | :--- |
| "Can I get reimbursed for an international business trip?" | `travel_policy.md` 0.783, `security_policy.md` 0.562, `engineering_guidelines.md` 0.549 |
| "get money back for a work trip" | `travel_policy.md` 0.741, `security_policy.md` 0.563, `engineering_guidelines.md` 0.530 |

The second query shares almost no words with the document ("reimbursement", "business travel"), yet the right document still ranks first. This confirms that retrieval matches meaning rather than keywords.

### Grounded answers (`POST /ask`)

| Question | Answer (summary) | Time |
| :--- | :--- | :--- |
| "What should I do after a security incident?" | Report it as soon as it is discovered, notify the security team, preserve evidence, avoid changing affected systems. Cites `security_policy.md chunk 0`. | about 4 s |
| "How soon must expense reports be submitted?" | "Within 14 days after the trip ends." Cites `travel_policy.md chunk 0`. | about 5.6 s |
| "What is the capital of Australia?" | "I do not know. The provided context does not contain information about the capital of Australia." | about 4.7 s |

The third case shows the grounding rule working: when the documents don't contain the answer, the model declines instead of using its own knowledge.

### Delete (`DELETE /documents/{id}`)

Tested with a throwaway document (`cafeteria.md`) so the three example documents stayed indexed.

| Step | Result |
| :--- | :--- |
| Upload the throwaway document | 201 |
| Search "pizza on Friday" | `cafeteria.md` is the top hit (0.793) |
| `DELETE` the document | 204 |
| `GET` the same id | 404 |
| File in `app/storage/uploaded_docs/` | Removed |
| Search "pizza on Friday" again | Only the 3 example documents are returned |
| `DELETE` the same id again | 404 |

### Error handling

| Case | Result |
| :--- | :--- |
| Empty or blank query (`/search`) | 400 `Query must not be empty.` |
| Empty question (`/ask`) | 400 `Question must not be empty.` |
| `top_k=0` | 422 (validation) |
| Upload of a `.pdf` | 400 `Unsupported file type. Only .txt and .md files are supported.` |
| Unknown document id | 404 `Document not found.` |
| Invalid API key (separate test instance) | 502 `Gemini API request failed (400): API key not valid.` The uploaded document was marked `failed`. |
| Missing API key | 503 `GEMINI_API_KEY is not configured.` |

Other Gemini error mappings (timeout to 504, connection error or 429/503 to 503) are covered by the offline tests, not by live calls.

## 3. Known issue: not reproduced

In the first batch of live tests, two `POST /ask` calls returned output that could not be parsed as JSON, and those two requests do not appear in the server log. The same questions were sent again four times afterwards and all returned HTTP 200 with correct answers. The server log shows no errors or tracebacks. The cause is unknown. If an empty or failed `/ask` response appears again, capture the HTTP status and the server log (`/tmp/rag-api.log` when started as described in `start-rag.md`).

## 4. Not tested

- Multi-chunk documents with live Gemini (all three example files are small and produce 1 chunk each).
- Documents large enough to need more than one embedding batch (100 chunks per batch). This is covered by an offline test with a fake client.
- Running with a Qdrant server through Docker Compose (Docker is not installed on the test machine). Only embedded mode was tested.
- Concurrent requests and long-running load.
- Rate-limit (429) and timeout behavior against the real API.

## 5. Reproduce

```bash
uv sync
cp .env.example .env            # set GEMINI_API_KEY and QDRANT_PATH=./data/qdrant
uv run pytest                   # offline checks
uv run uvicorn app.main:app     # then use the curl examples in start-rag.md
```
