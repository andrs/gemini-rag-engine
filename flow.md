# Flujo de `POST /ask`

Ejemplo:

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"What should I do after a security incident?","top_k":5}'
```

`/ask` es el endpoint de **RAG** (Retrieval-Augmented Generation): primero
*recupera* los fragmentos más relevantes de tus documentos y luego pide a
Gemini que *responda usando solo esos fragmentos*.

## Diagrama

```
Cliente ──► api/ask.py ──► RAGService.ask()
                              │
                              ├─► RetrievalService.search()
                              │      ├─► EmbeddingService.embed_query()  ──► Gemini (gemini-embedding-2)
                              │      └─► VectorStore.search()            ──► Qdrant (query_points)
                              │
                              └─► LLMService.generate(prompt)            ──► Gemini (gemini-3.5-flash)
                                         │
Cliente ◄── {answer, sources} ◄──────────┘
```

## Paso a paso

### 1. La ruta — `app/api/ask.py`
Valida la petición (`AskRequest`: `question` y `top_k` entre 1 y 50). Si la
pregunta está vacía devuelve **400**. Luego llama a `rag_service.ask(...)`.
La ruta no tiene lógica de negocio ni `try/except`: los errores de Gemini los
convierte `app/api/errors.py` en 502/503/504.

### 2. Orquestación — `RAGService.ask()` (`app/services/rag_service.py`)
Hace dos cosas en secuencia:
1. Recuperar fuentes (`retrieval_service.search`).
2. Si no hay ninguna, devuelve `"There is not enough context..."` sin llamar
   al modelo. Si hay, construye el prompt y llama al LLM.

### 3. Recuperación — `RetrievalService.search()`
Es el mismo código que usa `/search`.

**3a. Embedding de la pregunta** (`EmbeddingService.embed_query`)
- `gemini-embedding-2` no tiene `task_type`, así que la tarea se indica con un
  prefijo: `task: search result | query: <pregunta>`.
- Se llama a `client.aio.models.embed_content` con
  `output_dimensionality=768`.
- Resultado: un vector de 768 números. **Llamada de red #1 a Gemini.**

**3b. Búsqueda vectorial** (`VectorStore.search`)
- `query_points()` en Qdrant con distancia **coseno** y `limit=top_k`.
- Cada punto trae su payload (`document_id`, `chunk_id`, `filename`,
  `chunk_index`, `text`) y un `score` (más alto = más parecido).
- No se consulta SQLite: el texto ya está guardado en el payload de Qdrant.

### 4. Construcción del prompt — `build_prompt()`
Se arma un texto con reglas + contexto + pregunta:

```
You are a helpful assistant that answers questions using only the provided context.
Rules: use only the context / say you don't know if it's not there / don't invent / mention sources

Context:
Source: security_policy.md chunk 0
<texto del chunk>

Source: engineering_guidelines.md chunk 0
<texto del chunk>
...

Question:
<pregunta>

Answer:
```

Esto es lo que "ancla" (*grounds*) la respuesta a tus documentos y reduce las
alucinaciones.

### 5. Generación — `LLMService.generate()`
- `client.aio.models.generate_content(model="gemini-3.5-flash", contents=prompt)`.
- **Llamada de red #2 a Gemini.** Es la parte más lenta (~2–3 s normalmente).
- Si `response.text` viene vacío o bloqueado por filtros de seguridad, se
  devuelve el texto de respaldo `"The model did not return an answer."`.

### 6. Respuesta
```json
{
  "answer": "Based on the provided context ... Report it, notify the security team, preserve evidence ...",
  "sources": [
    {"filename": "security_policy.md", "chunk_index": 0, "score": 0.7456, "text": "...", "...": "..."}
  ]
}
```
`sources` son los chunks que se pasaron al modelo, para que se pueda verificar
de dónde salió la respuesta.

## Manejo de errores

Todas las llamadas a Gemini pasan por `call_gemini()` (`app/services/gemini.py`),
que traduce las excepciones del SDK/httpx:

| Situación                            | Excepción               | HTTP |
|--------------------------------------|-------------------------|------|
| Sin `GEMINI_API_KEY`, red caída, 429, 503 | `GeminiUnavailableError` | 503 |
| Gemini no responde a tiempo          | `GeminiTimeoutError`    | 504  |
| Otro error de la API (clave inválida, etc.) | `GeminiRequestError` | 502  |
| Pregunta vacía                       | (validación de la ruta) | 400  |

## Por qué a veces tarda mucho

Casi todo el tiempo está en las **dos llamadas a Gemini**; Qdrant tarda
milisegundos. Cada llamada tiene un timeout de `GEMINI_TIMEOUT_SECONDS`
(120 s por defecto) y el SDK reintenta hasta 3 veces en 408/429/5xx. Si
Gemini o la red se atascan, una petición puede esperar ~2 min (o más con
reintentos) antes de fallar. En condiciones normales `/ask` tarda ~3 s y
`/search` ~0.3 s (que solo hace el embedding, sin generación).

## Diferencia con `/search`

| | `/search` | `/ask` |
|---|---|---|
| Embedding de la consulta | sí | sí |
| Búsqueda en Qdrant | sí | sí |
| Llamada al modelo generativo | **no** | sí |
| Devuelve | chunks + score | respuesta + chunks usados |
