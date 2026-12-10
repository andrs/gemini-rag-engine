# Cómo arrancar la aplicación (semantic-search-mvp con Gemini)

Esta guía explica, paso a paso, cómo poner en marcha la API de búsqueda semántica y RAG que usa la API de Google Gemini (`google-genai`) para los embeddings (`gemini-embedding-2`) y para generar las respuestas (`gemini-3.5-flash`).

## 1. Requisitos

- Linux, macOS o WSL.
- [`uv`](https://docs.astral.sh/uv/) (gestiona Python y las dependencias).
- Una **clave de API de Gemini**, que se crea en https://aistudio.google.com/apikey
- Qdrant, de una de estas dos formas:
  - **Embebido** (sin Docker, la opción más sencilla): se activa con `QDRANT_PATH`.
  - **Servidor con Docker Compose**.

Instalar `uv` si no lo tienes:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## 2. Instalar dependencias

Desde la carpeta del proyecto:

```bash
cd rag_with_gemini
uv sync
```

El archivo `.python-version` fija Python 3.12, así que `uv` lo descarga automáticamente si hace falta.

## 3. Configurar la clave de API

```bash
cp .env.example .env
```

Abre `.env` y rellena la clave:

```text
GEMINI_API_KEY=tu_clave_aqui
```

Notas de seguridad:

- `.env` está en `.gitignore`: **no se sube al repositorio**.
- No pegues la clave en el código, en el README ni en el chat. Si se expone, revócala en AI Studio y crea otra.
- La clave se guarda como `SecretStr`, así que no aparece en logs ni en la representación de `Settings`.

## 4. Elegir cómo ejecutar Qdrant

### Opción A: Qdrant embebido (sin Docker)

En `.env`, descomenta o rellena:

```text
QDRANT_PATH=./data/qdrant
```

Qdrant se ejecuta dentro del propio proceso de la API y guarda los vectores en esa carpeta (`data/qdrant/` está en `.gitignore`).

### Opción B: Qdrant con Docker Compose

Deja `QDRANT_PATH` vacío y arranca el servidor:

```bash
docker compose up -d
```

Qdrant queda escuchando en `localhost:6333`. Si usas Podman, ejecuta el equivalente con `podman compose`.

## 5. Arrancar la API

```bash
uv run uvicorn app.main:app --reload
```

Al arrancar, la aplicación:

1. crea la carpeta de subidas `app/storage/uploaded_docs/`,
2. crea las tablas de SQLite en `data/app.db`,
3. crea la colección de Qdrant (o comprueba que su tamaño de vector coincide con `EMBEDDING_VECTOR_SIZE`).

La API queda disponible en:

- http://localhost:8000
- Swagger UI interactivo: http://localhost:8000/docs

> Si la colección de Qdrant ya existía con otro tamaño de vector (por ejemplo, 384 de la versión antigua con sentence-transformers), la API se niega a arrancar con un mensaje claro. Borra la colección o cambia `QDRANT_COLLECTION` y vuelve a subir los documentos.

## 6. Probar los endpoints

Con la API en marcha, en otra terminal:

```bash
# Salud
curl http://localhost:8000/health

# Subir un documento (se trocea, se generan embeddings con Gemini y se indexa)
curl -X POST http://localhost:8000/documents/upload \
  -F "file=@example_documents/travel_policy.md"

# Listar documentos
curl http://localhost:8000/documents

# Búsqueda semántica (solo embeddings, no llama al modelo generativo)
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"query":"Can I get reimbursed for an international business trip?","top_k":5}'

# Pregunta con RAG (recupera fragmentos y responde con Gemini)
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"What should I do after a security incident?","top_k":5}'

# Borrar un documento (metadatos, vectores y archivo)
curl -X DELETE http://localhost:8000/documents/<document_id>
```

Orden recomendado para una prueba completa: subir los tres archivos de `example_documents/`, buscar, preguntar y, por último, borrar uno y comprobar que desaparece de los resultados.

## 7. Ejecutar los tests

Los tests son **offline**: usan un cliente Gemini falso, SQLite temporal y Qdrant en memoria. No necesitan clave de API, Docker, Qdrant ni conexión a internet, y no consumen cuota de Gemini. La API no tiene que estar arrancada.

Solo hace falta haber ejecutado `uv sync` (paso 2), que también instala las herramientas de desarrollo (`pytest`, `ruff`, `mypy`).

### Ejecutar todos los tests

```bash
uv run pytest
```

Resultado esperado (el número puede cambiar si se añaden tests):

```text
68 passed in 3.4s
```

### Variantes útiles

```bash
uv run pytest -v                                # un renglón por test (nombres completos)
uv run pytest -x                                # se detiene en el primer fallo
uv run pytest tests/test_api.py                 # solo un archivo
uv run pytest tests/test_api.py::test_health    # un test concreto
uv run pytest -k "search"                       # tests cuyo nombre contenga "search"
uv run pytest -k "gemini and not upload"        # combinaciones de filtros
uv run pytest --lf                              # repite solo los que fallaron la última vez
```

### Qué cubre cada archivo

| Archivo | Qué comprueba |
| :--- | :--- |
| `tests/test_api.py` | La API completa de extremo a extremo: subida, listado, detalle, borrado, `/search`, `/ask`, validaciones (400/422) y el mapeo de errores de Gemini a 502/503/504. Usa la app real con SQLite temporal, Qdrant en memoria y Gemini simulado. |
| `tests/test_llm_service.py` | Generación de respuestas con Gemini: texto, respuesta vacía, timeout, errores de conexión, 429/503 y otros errores de la API. |
| `tests/test_embedding_service.py` | Embeddings: prefijos de documento y consulta, dimensiones, división en lotes de 100 y verificación del número de vectores. |
| `tests/test_ingestion_service.py` | Indexado de un documento, reversión de fragmentos si falla Qdrant, estado `failed` y error por falta de `GEMINI_API_KEY`. |
| `tests/test_retrieval_service.py` | Que la consulta se convierte en vector y se pasa `top_k` a Qdrant. |
| `tests/test_vector_store.py` | Colección de Qdrant: creación, rechazo de tamaño de vector distinto, búsqueda ordenada y borrado por documento. |
| `tests/test_repositories.py` | Repositorio SQLite: CRUD de documentos y fragmentos, claves foráneas y borrado en cascada. |
| `tests/test_chunker.py` y `tests/test_document_loader.py` | Troceado por palabras con solapamiento y lectura de `.txt` / `.md`. |

Los ayudantes compartidos están en `tests/fakes.py` (cliente Gemini falso con embeddings deterministas) y `tests/conftest.py` (base de datos temporal).

### Comprobaciones de calidad (lint y tipos)

Conviene ejecutarlas junto con los tests antes de dar un cambio por terminado:

```bash
uv run ruff check app tests     # estilo, imports, errores comunes y código async bloqueante
uv run mypy app                 # tipado estático
```

Ambas deben terminar sin errores (`All checks passed!` y `Success: no issues found`).

### Probar contra Gemini de verdad (opcional)

Los tests nunca llaman a Gemini. Para validar tu clave y los modelos con la API real, arranca la aplicación (pasos 5 y 6) y lanza las peticiones `curl` de la sección 6: si `/search` y `/ask` responden con datos, la integración funciona.

### Si un test falla

- Ejecuta `uv sync` por si faltan dependencias.
- Vuelve a ejecutar solo ese test con `-x -v` para ver el detalle.
- Si todos fallan con errores de importación, comprueba que estás dentro de `rag_with_gemini/` y usas `uv run` (no el Python del sistema).

## 8. Variables de entorno

| Variable | Por defecto | Descripción |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | _(vacía)_ | **Obligatoria** para subir, buscar y preguntar. |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Modelo que genera las respuestas de `/ask`. |
| `GEMINI_TIMEOUT_SECONDS` | `120` | Tiempo máximo de espera por llamada. |
| `GEMINI_MAX_ATTEMPTS` | `3` | Intentos con espera exponencial ante errores transitorios (429, 5xx). |
| `EMBEDDING_MODEL` | `gemini-embedding-2` | Modelo de embeddings. |
| `EMBEDDING_VECTOR_SIZE` | `768` | Dimensiones del vector (128–3072). Debe coincidir con la colección. |
| `QDRANT_PATH` | _(vacía)_ | Si se define, Qdrant corre embebido en esa ruta. |
| `QDRANT_HOST` / `QDRANT_PORT` | `localhost` / `6333` | Servidor Qdrant (cuando `QDRANT_PATH` está vacío). |
| `QDRANT_COLLECTION` | `documents` | Nombre de la colección. |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/app.db` | Base de datos de metadatos (asíncrona). |
| `UPLOAD_DIR` | `app/storage/uploaded_docs` | Carpeta de archivos subidos. |

## 9. Errores frecuentes

| Síntoma | Causa probable | Solución |
| :--- | :--- | :--- |
| `503` con `GEMINI_API_KEY is not configured.` | Falta la clave en `.env`. | Rellena `GEMINI_API_KEY` y reinicia la API. |
| `502` con `Gemini API request failed (401/400...)` | Clave inválida, revocada o petición incorrecta. | Genera una clave nueva en AI Studio y actualiza `.env`. |
| `503` con `temporarily unavailable (429/503)` | Cuota agotada o Gemini saturado. | Espera y reintenta; revisa la cuota de tu proyecto. |
| `504` | Gemini no respondió a tiempo. | Sube `GEMINI_TIMEOUT_SECONDS` o reintenta. |
| La API no arranca: `stores N-dimensional vectors` | La colección de Qdrant tiene otro tamaño de vector. | Borra la colección o usa otro `QDRANT_COLLECTION` y reindexa. |
| La API no arranca: error de conexión a Qdrant | No hay servidor Qdrant activo. | `docker compose up -d` o usa `QDRANT_PATH`. |
| Documento en estado `failed` | Falló la lectura, los embeddings o el guardado de vectores. | Revisa el mensaje de error, corrígelo y vuelve a subir el archivo. |

## 10. Estructura del flujo

```text
Subida:    POST /documents/upload -> guardar archivo -> trocear (WordChunker)
           -> embeddings Gemini -> metadatos en SQLite -> vectores en Qdrant
Búsqueda:  POST /search -> embedding de la consulta -> Qdrant -> fragmentos con score
Pregunta:  POST /ask    -> igual que /search -> prompt con contexto -> Gemini -> respuesta + fuentes
```

`/search` nunca llama al modelo generativo; solo `/ask` lo usa.
