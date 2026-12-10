# Un buen sistema RAG: evidencia correcta, permisos y trazabilidad

[← Volver a la estrategia](../strategy.md)

> Un buen sistema RAG no es el que suena más inteligente, sino el que **encuentra la evidencia correcta**, **respeta quién puede verla** y **deja claro de dónde sale cada respuesta**.

Este documento desarrolla las tres partes de la frase y explica **cómo se implementarían en `semantic-search-mvp`**, qué clase cambia en cada caso y cómo se comprueba que funciona.

```text
Consulta + identidad
      │
      ▼
 [2] Filtro de permisos ──► solo candidatos autorizados
      │
      ▼
 [1] Búsqueda (híbrida) + rerank + umbral ──► evidencia correcta, o "no hay evidencia"
      │
      ▼
 Generación fundamentada
      │
      ▼
 [3] Respuesta + citas + fuentes + traza
```

El orden importa: **permisos primero, relevancia después, citas al final**. Si se invierte (por ejemplo, filtrando permisos tras el rerank), el sistema falla de forma silenciosa.

---

# Parte A. Los tres pilares

## 1. Encontrar la evidencia correcta (calidad de recuperación)

**Idea central:** el LLM solo puede ser tan bueno como los fragmentos que recibe. Si el retrieval falla, un modelo muy capaz producirá una respuesta fluida y mal fundamentada. Ese es el caso en que "suena inteligente" pero no lo es.

### Dónde se pierde la evidencia

| Etapa | Fallo típico | Mitigación |
|---|---|---|
| **Ingesta** | Texto mal extraído, documentos vacíos o duplicados | Validar al cargar (ya existe `ValueError` si el archivo está vacío) |
| **Chunking** | Chunks que cortan una idea por la mitad, o demasiado grandes y diluidos | Ajustar `chunk_size` y `overlap`; chunking por estructura (títulos de Markdown, párrafos) en lugar de solo por palabras |
| **Embedding** | Consulta y documento en "espacios" distintos | Mismo modelo y mismos prefijos (`title: … \| text: …` y `task: search result \| query: …`), como ya hace el proyecto |
| **Búsqueda** | La similitud vectorial pura falla con nombres propios, códigos o siglas | Búsqueda híbrida (vectorial + BM25/keyword) con fusión RRF |
| **Ranking** | El top-k trae ruido en las primeras posiciones | Reranker sobre los ~20-50 candidatos |
| **Prompt** | Demasiado contexto o contexto irrelevante | Umbral de score mínimo, límite de chunks, orden por relevancia |

### Cómo saber si funciona: evaluar el retrieval por separado

1. Crear un **golden set**: 30-100 preguntas, cada una con el documento o chunk que debería recuperarse. El corpus de `example_documents/` sirve de base.
2. Medir **recall@k** (¿está la evidencia correcta entre los k primeros?), **MRR** (¿en qué posición aparece?) y **precision@k**.
3. Cambiar una variable cada vez (tamaño de chunk, overlap, k, híbrido sí/no) y comparar.
4. Incluir preguntas **sin respuesta** en el corpus. Un buen sistema debe decir "no encontré evidencia" y no inventar.

### Separar "no sé" de "no encontré"

Si el mejor score está por debajo de un umbral, `/ask` debería responder que no hay evidencia suficiente. Hoy `RAGService` solo devuelve `NO_CONTEXT_ANSWER` cuando **no se recupera nada**, y como una búsqueda vectorial siempre devuelve algo, esa rama casi nunca se activa.

---

## 2. Respetar quién puede verla (control de acceso)

**Idea central:** un RAG convierte el acceso a documentos en algo implícito. Si el índice mezcla documentos de todos y el retrieval no filtra, el modelo puede resumir, para un usuario sin permiso, un documento que nunca debió ver. La fuga ocurre sin que nadie abra el archivo.

### Principios

1. **Filtrar en el retrieval, nunca después ni en el prompt.** Pedirle al modelo que "no revele información confidencial" no es un control de seguridad. El fragmento no autorizado no debe llegar al contexto.
2. **Aplicar los permisos como filtro en la consulta al vector store**, no sobre los resultados ya devueltos. Filtrar después reduce el top-k efectivo (pides 5, quitas 3 y quedan 2).
3. **La identidad viene del servidor, no del cliente.** El usuario y sus grupos salen de una credencial autenticada, no de un `user_id` en el body.
4. **Los permisos viajan con cada chunk**, en el payload de Qdrant.

### Puntos que suelen olvidarse

- **Sincronía de permisos:** si cambian los permisos del documento, hay que actualizar el payload de sus puntos.
- **Borrado:** el proyecto ya borra por `document_id`; un borrado debe eliminar también los vectores.
- **Fugas laterales:** logs, cachés y UIs de depuración pueden exponer fragmentos. Una caché de respuestas debe incluir la identidad en su clave.
- **Prompt injection en documentos:** el contexto recuperado son datos no confiables y se delimita claramente en el prompt.
- **Tests de aislamiento:** el usuario A nunca recibe chunks de B, ni en `/search` ni en `/ask`.

---

## 3. Dejar claro de dónde sale cada respuesta (trazabilidad y citas)

**Idea central:** una respuesta sin origen verificable obliga al usuario a confiar a ciegas. Con citas puede comprobarla en segundos y descubrir si el sistema se equivocó.

### Niveles de trazabilidad

1. **Devolver las fuentes junto con la respuesta** (`filename`, `chunk_index`, texto, score). Ya ocurre en `AskResponse.sources`.
2. **Citas en línea:** numerar los chunks en el prompt (`[1]`, `[2]`…) y pedir al modelo que cite el número tras cada afirmación. Se valida por código que los números citados existen.
3. **Citas verificables:** pedir una cita textual corta y comprobar que aparece literalmente en el chunk.
4. **Localización precisa:** guardar sección, página u offsets, no solo `chunk_index`.

### Comportamientos que definen un sistema honesto

- Responder solo con lo recuperado.
- Mostrar solo las fuentes que se usaron, no todo el top-k.
- Señalar conflictos entre documentos y avisar de documentos antiguos (requiere fecha/versión).
- Registro de auditoría: quién preguntó, qué chunks se recuperaron, con qué modelo y prompt. Ese registro contiene contenido sensible y necesita su propio control de acceso.

### Cómo medirlo

- **Fidelidad (faithfulness):** ¿cada afirmación está respaldada por los chunks citados?
- **Precisión de citas:** ¿la cita apunta al chunk que contiene el dato?
- **Tasa de abstención correcta:** ¿se niega a responder cuando la evidencia no está?

---

# Parte B. Cómo se implementaría

## Estado actual (punto de partida)

| Capacidad | Hoy | Dónde |
|---|---|---|
| Fuentes en la respuesta | Sí (`filename`, `chunk_index`, `score`, `text`) | `AskResponse.sources` |
| Prompt fundamentado | Sí, pide "mencionar las fuentes" en texto libre | `PROMPT_TEMPLATE` en `rag_service.py` |
| Abstención | Solo si no se recupera nada | `NO_CONTEXT_ANSWER` en `rag_service.py` |
| Umbral de score | No | `VectorStore.search()` |
| Filtros de acceso | No | `VectorStore.search()` solo recibe vector y `top_k` |
| Autenticación | No (recorte intencional, ver README "Limitations") | |
| Evaluación | No | `scripts/` |

## Orden recomendado

| Fase | Contenido | Cambia el alcance | Esfuerzo |
|---|---|---|---|
| 1 | Citas numeradas y validadas en `/ask` | No | Bajo |
| 2 | Umbral `min_score` y abstención real | No | Bajo |
| 3 | Script de evaluación (recall@k, MRR) | No | Medio |
| 4 | Control de acceso (identidad + filtro en Qdrant) | **Sí: añade auth** | Medio |
| 5 | Búsqueda híbrida o rerank | **Sí: nueva dependencia** | Medio-alto |

Las fases 1-3 encajan con las reglas del proyecto ("mantenerlo simple", sin frameworks). Las fases 4 y 5 requieren confirmación explícita, porque el CLAUDE.md pide no añadir auth ni dependencias pesadas salvo que se pida.

---

## Fase 1. Citas numeradas y validadas

**Archivos:** `app/services/rag_service.py`, `app/schemas/ask.py`, `README.md`, `tests/`.

**Cambios:**

1. En `build_prompt`, numerar cada fuente y pedir citas con ese número:

```python
def build_prompt(question: str, sources: list[SearchResult]) -> str:
    context = "\n\n".join(
        f"[{i}] Source: {s['filename']} chunk {s['chunk_index']}\n{s['text']}"
        for i, s in enumerate(sources, start=1)
    )
    return PROMPT_TEMPLATE.format(context=context, question=question)
```

Y en `PROMPT_TEMPLATE` sustituir la regla "Mention the sources used." por:
`- After each claim, cite its source number in brackets, like [1]. Only cite numbers that appear in the context.`

2. Extraer y validar las citas tras la generación:

```python
CITATION_PATTERN = re.compile(r"\[(\d+)\]")

def extract_citations(answer: str, source_count: int) -> list[int]:
    cited = {int(n) for n in CITATION_PATTERN.findall(answer)}
    return sorted(n for n in cited if 1 <= n <= source_count)  # descarta números inventados
```

3. Ampliar el esquema de respuesta sin romper el actual:

```python
class AskResponse(BaseModel):
    answer: str
    sources: list[SearchResultRead]   # todo lo recuperado (como hoy)
    cited: list[int]                  # números (base 1) de las fuentes realmente citadas
```

`RAGAnswer` (el `TypedDict`) gana el campo `cited`. Si el modelo cita un número fuera de rango, se ignora; si no cita nada, `cited` queda vacío y el cliente puede mostrarlo como respuesta "sin respaldo explícito".

**Tests (con el fake de Gemini de `tests/fakes.py`):**
- El fake devuelve `"Dato [1] y otro [2]."` → `cited == [1, 2]`.
- El fake devuelve `[9]` con 3 fuentes → `cited == []`.
- El prompt enviado contiene `[1] Source:` (el fake puede capturar el prompt).

**Verificación:** `uv run pytest`, `uv run ruff check app tests && uv run mypy app`.

---

## Fase 2. Umbral de relevancia y abstención

**Archivos:** `app/core/config.py`, `app/services/vector_store.py`, `app/services/retrieval_service.py`, `app/api/dependencies.py`, `.env.example`, `README.md`.

**Cambios:**

1. Nueva opción de configuración, con un valor por defecto que no cambie el comportamiento actual:

```python
min_score: float = Field(default=0.0, ge=0.0, le=1.0)
```

2. `VectorStore.search()` acepta `score_threshold` y lo pasa a `query_points()`, que lo soporta de forma nativa (con distancia coseno, mayor score = más parecido):

```python
async def search(self, query_vector, top_k, score_threshold: float | None = None):
    response = await self.client.query_points(
        collection_name=self.collection_name,
        query=query_vector,
        limit=top_k,
        score_threshold=score_threshold,
        with_payload=True,
    )
```

3. `RetrievalService` recibe `min_score` desde `dependencies.py` (donde ya se construyen los servicios por petición) y lo pasa al vector store.

4. Con el umbral activo, `RAGService.ask()` recibe lista vacía cuando nada alcanza el score y devuelve `NO_CONTEXT_ANSWER` **sin llamar al modelo**. Ahorra coste y evita alucinaciones.

**Cómo elegir el valor:** no se adivina. Se obtiene de la fase 3: se miran los scores de las preguntas con respuesta y de las preguntas sin respuesta y se elige el corte que las separa. Con `gemini-embedding-2` los scores dependen del corpus, así que el valor debe calibrarse con datos propios.

**Tests:** con Qdrant en memoria, un documento sobre viajes y una pregunta sobre otro tema con `min_score` alto → `/ask` devuelve `NO_CONTEXT_ANSWER`, `sources == []` y el fake de generación **no** fue llamado.

**Invariante a respetar:** `/search` nunca llama al modelo de generación. El umbral se aplica también en `/search` (solo cambia el filtrado).

---

## Fase 3. Evaluación del retrieval

**Archivos nuevos:** `scripts/eval_retrieval.py` y `eval/golden_set.json` (o dentro de `tests/` si se quiere versionar junto al código).

**Formato del golden set:**

```json
[
  {"question": "¿Cuántos días de vacaciones tengo?", "expected_filename": "politica_vacaciones.md"},
  {"question": "¿Cuál es el precio de la luna?",       "expected_filename": null}
]
```

`null` marca preguntas **sin respuesta** en el corpus (sirven para calibrar el umbral y medir abstención).

**Lógica del script (usa `RetrievalService` directamente, sin pasar por HTTP):**

```python
for case in cases:
    results = await retrieval.search(case["question"], top_k=K)
    filenames = [r["filename"] for r in results]
    if case["expected_filename"] is None:
        no_answer_scores.append(results[0]["score"] if results else 0.0)
        continue
    hit = case["expected_filename"] in filenames
    recall += hit
    rank = filenames.index(case["expected_filename"]) + 1 if hit else None
    mrr += 1 / rank if rank else 0
```

**Salida:** recall@k, MRR, y la distribución de scores de las preguntas con y sin respuesta, para elegir `MIN_SCORE`.

**Uso:** se ejecuta a mano contra el Qdrant real (necesita `GEMINI_API_KEY` para embeber las consultas), **no forma parte de `pytest`**, porque las reglas del proyecto prohíben que un test llame a la API real. Opcionalmente, una versión offline con el fake sirve de test de humo del propio script.

**Método:** cambiar una variable por vez (`chunk_size`, `overlap`, `top_k`) y anotar los resultados en `results.md`.

---

## Fase 4. Control de acceso

> Requiere confirmar antes de implementar: introduce autenticación, que el README lista hoy como recorte intencional.

### 4.1 Modelo de datos

`Document` gana columnas:

```python
owner_id: Mapped[str]
visibility: Mapped[str]            # "private" | "group" | "public"
allowed_groups: Mapped[str]        # JSON o CSV simple, p. ej. "engineering,security"
```

**Aviso:** el proyecto usa `create_all` sin migraciones, así que las tablas existentes **no** se alteran. En desarrollo hay que borrar `data/app.db` (y recrear el índice). Es coherente con "sin migraciones", pero hay que documentarlo en el README.

### 4.2 Identidad

La opción más simple y didáctica: claves de API estáticas mapeadas a usuarios en configuración, enviadas en la cabecera `X-API-Key`.

```python
# app/core/config.py
api_users: dict[str, dict] = {}   # {"key-abc": {"user_id": "u1", "groups": ["engineering"]}}
```

```python
# app/api/dependencies.py
@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    groups: list[str]

async def get_current_user(x_api_key: Annotated[str, Header()], settings: SettingsDep) -> CurrentUser:
    user = settings.api_users.get(x_api_key)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid API key.")
    return CurrentUser(**user)

CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]
```

Si más adelante hace falta algo real, se sustituye esta función por la validación de un JWT sin tocar el resto, porque las rutas dependen solo de `CurrentUserDep`.

### 4.3 Payload y filtro en Qdrant

En `VectorStore.upsert_chunks()` se añaden al payload `owner_id`, `visibility` y `allowed_groups` (lista). Se crean índices de payload para que el filtrado sea eficiente (`create_payload_index`, en `ensure_collection()`).

El filtro se construye en un helper y se pasa a `query_points(query_filter=...)`. Con `should` (OR):

```python
def access_filter(user: CurrentUser) -> models.Filter:
    return models.Filter(
        should=[
            models.FieldCondition(key="owner_id", match=models.MatchValue(value=user.user_id)),
            models.FieldCondition(key="visibility", match=models.MatchValue(value="public")),
            models.FieldCondition(key="allowed_groups", match=models.MatchAny(any=user.groups)),
        ]
    )
```

### 4.4 Capas

- `RetrievalService.search(query, user, top_k)`: la identidad es **obligatoria**, sin valor por defecto, para que sea imposible olvidar el filtro.
- `/search` y `/ask` heredan el filtro porque ambos pasan por `RetrievalService`.
- `GET`/`DELETE` de documentos comprueban propiedad (el `DocumentRepository` filtra por `owner_id`).
- La ingesta asigna `owner_id` desde `CurrentUser` y la visibilidad desde el formulario de subida (por defecto `private`).

### 4.5 Tests de aislamiento (obligatorios)

Siguiendo el patrón de `tests/test_api.py` (SQLite temporal, Qdrant `:memory:`, fake de Gemini):

1. El usuario A sube un documento privado; el usuario B hace `/search` y `/ask` → **0 resultados** y respuesta de abstención.
2. Un documento con `allowed_groups=["security"]` es visible para un usuario del grupo y no para otro.
3. Un documento `public` es visible para todos.
4. Sin cabecera `X-API-Key` → 401.
5. B no puede borrar ni leer el documento de A (404 o 403).
6. Cambiar `visibility` actualiza el payload de Qdrant (`set_payload` filtrando por `document_id`).

---

## Fase 5. Búsqueda híbrida y reranker (opcional)

> Solo se justifica si la evaluación de la fase 3 muestra fallos de recall con códigos, siglas o nombres propios.

### Híbrida

- Qdrant ≥ 1.10 soporta **vectores densos y dispersos** en la misma colección y fusión con RRF mediante `prefetch` + `FusionQuery`. Está dentro de la línea de versiones del proyecto (servidor 1.12.6).
- Hace falta un generador de vectores dispersos BM25 (por ejemplo `fastembed`). Es una **dependencia nueva**: se añade con `uv add`, nunca editando `uv.lock` a mano.
- Cambia la colección (vectores nombrados dense + sparse), así que hay que **recrear la colección y reindexar**, igual que si se cambiara el modelo de embeddings.

### Reranker

- Se recuperan ~30 candidatos y se reordenan, quedándose con los `top_k` mejores.
- Opción sin dependencias nuevas: pedir a Gemini que puntúe cada candidato. Es más lento y caro por consulta, por lo que debe ser configurable (`RERANK_ENABLED`).
- Se implementaría como un servicio nuevo (`RerankService`) que envuelve a `RetrievalService`, sin tocar las rutas.

**Criterio de aceptación:** mejora medible de recall@k o MRR en el golden set de la fase 3. Si no mejora, no se incorpora.

---

## Extra: registro de auditoría (opcional, después de la fase 4)

Tabla `QueryLog` en SQLite: `id`, `user_id`, `question`, `chunk_ids` (JSON), `model`, `created_at`. Permite reproducir una respuesta dudosa.

Precauciones:
- Contiene preguntas y referencias a contenido sensible: solo accesible para administradores.
- No guardar la clave de API ni el texto completo de los chunks, solo sus ids.
- Definir cuánto tiempo se conserva.

---

## Documentación a actualizar en cada fase

El CLAUDE.md exige mantener sincronizados los documentos de cara al lector:

| Si cambia… | Actualizar |
|---|---|
| Formato de `/ask` (campo `cited`) | `README.md` (ejemplos de respuesta) |
| Claves de configuración (`MIN_SCORE`, `API_USERS`, `RERANK_ENABLED`) | `.env.example` y `README.md` |
| Auth y modelo de datos | `README.md` → sección "Limitations" (quitar el recorte) y avisar de borrar `data/app.db` |
| Colección con vectores dispersos | `README.md` y `CLAUDE.md` (invariantes del vector store) |

## Criterios de aceptación globales

- `uv run pytest` pasa sin Qdrant ni clave de Gemini.
- `uv run ruff check app tests && uv run mypy app` limpios.
- Ningún test llama a la API real de Gemini.
- Un usuario sin permiso no obtiene, ni en `/search` ni en `/ask`, ningún fragmento de un documento ajeno.
- Cada respuesta de `/ask` indica qué fuentes cita, y las citas inexistentes se descartan.
- Ante una pregunta sin evidencia, el sistema se abstiene sin llamar al modelo.
- Hay un número (recall@k, MRR) que permite comparar cambios en el retrieval.
