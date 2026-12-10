# Funcionalidad en detalle: cómo funciona `semantic-search-mvp`

Este documento explica, pieza por pieza, cómo funciona la aplicación de búsqueda semántica y RAG con Gemini. Cada sección describe **qué hace** la pieza, **cómo lo hace** (con referencias a archivo y línea), **por qué está diseñada así** y **qué límites o detalles sutiles** conviene conocer.

Las referencias como `app/main.py:14` apuntan al código actual del repositorio.

## Índice

1. [Arranque de la aplicación](#1-arranque-de-la-aplicación)
2. [Inyección de dependencias](#2-inyección-de-dependencias)
3. [El modelo de SQLite](#3-el-modelo-de-sqlite)
4. [Métodos del repositorio](#4-métodos-del-repositorio)
5. [Subida de documentos](#5-subida-de-documentos)
6. [Carga de documentos](#6-carga-de-documentos)
7. [Troceado (chunking)](#7-troceado-chunking)
8. [Embeddings](#8-embeddings)
9. [Almacenamiento vectorial con Qdrant](#9-almacenamiento-vectorial-con-qdrant)
10. [Búsqueda en Qdrant](#10-búsqueda-en-qdrant)
11. [El servicio de ingesta](#11-el-servicio-de-ingesta)
12. [El endpoint de búsqueda](#12-el-endpoint-de-búsqueda)
13. [Respuestas fundamentadas (grounded QA)](#13-respuestas-fundamentadas-grounded-qa)
14. [Los esquemas como contrato de la API](#14-los-esquemas-como-contrato-de-la-api)
15. [Borrado y consistencia de datos](#15-borrado-y-consistencia-de-datos)
16. [Depuración y la frontera de la recuperación](#16-depuración-y-la-frontera-de-la-recuperación)
17. [Diseño del prompt y calidad de las respuestas](#17-diseño-del-prompt-y-calidad-de-las-respuestas)

### Mapa general

```text
                    ┌──────────────────────── FastAPI (app/api) ───────────────────────┐
 Cliente ──HTTP──►  │  /documents/*            /search                 /ask            │
                    └──────┬─────────────────────┬───────────────────────┬─────────────┘
                           │                     │                       │
                  IngestionService       RetrievalService  ◄──────  RAGService
                  │  │  │  │  │               │      │                   │
       DocumentLoader │  │  │  │      EmbeddingService │               LLMService
          WordChunker │  │  │           │             │                   │
                      │  │  └──► VectorStore ◄────────┘                   │
                      │  │           │                                    │
           DocumentRepository        ▼                                    ▼
                  │               Qdrant                         Gemini (generate)
                  ▼           (vectores + payload)
               SQLite                      EmbeddingService ──► Gemini (embed)
       (documentos + fragmentos)
```

Tres almacenes guardan el estado: **SQLite** (metadatos), **Qdrant** (vectores) y el **disco** (archivo original). Gemini es un servicio externo que no guarda nada de la aplicación.

---

## 1. Arranque de la aplicación

### Qué hace

Antes de aceptar peticiones, la aplicación prepara todo lo que necesita: la carpeta de subidas, las tablas de SQLite y la colección de Qdrant. Al apagarse, libera las conexiones.

### Cómo funciona

El arranque está en la función `lifespan` de `app/main.py:13-19`:

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    get_settings().upload_dir.mkdir(parents=True, exist_ok=True)   # 1. carpeta de subidas
    await create_tables(get_engine())                               # 2. tablas SQLite
    await get_vector_store().ensure_collection()                    # 3. colección Qdrant
    yield                                                           # --- la app atiende peticiones ---
    await close_resources()                                         # 4. cierre ordenado
```

Paso a paso:

1. **Configuración.** `get_settings()` (`app/core/config.py:25-27`) construye un objeto `Settings` a partir de variables de entorno y del archivo `.env`. Está decorado con `@lru_cache`, así que el `.env` **se lee una sola vez**: si cambias un valor, tienes que reiniciar la API.
2. **Carpeta de subidas.** Se crea `app/storage/uploaded_docs/` si no existe.
3. **Motor de base de datos.** `get_engine()` crea el motor asíncrono de SQLAlchemy. Antes, `ensure_sqlite_parent_dir` (`app/core/database.py:16-19`) crea la carpeta `data/` para que SQLite pueda crear el archivo `app.db`.
4. **Tablas.** `create_tables` ejecuta `Base.metadata.create_all` dentro de una transacción (`app/core/database.py:42-44`). Como `create_all` es síncrono, se ejecuta con `run_sync`.
5. **Colección de Qdrant.** `ensure_collection` crea la colección si no existe o comprueba que su tamaño de vector coincide con `EMBEDDING_VECTOR_SIZE` (ver sección 9). Si no coincide, lanza `RuntimeError` y **la aplicación no arranca**.
6. **Registro de rutas y errores.** Fuera de `lifespan`, `app/main.py:22-33` crea la app, registra el manejador de errores de Gemini y añade los tres routers (`documents`, `search`, `ask`) más `/health`.
7. **Apagado.** Tras el `yield`, `close_resources` (`app/api/dependencies.py:65-68`) cierra el cliente de Qdrant y libera el pool de conexiones de SQLite.

### Por qué está diseñado así

- **Fallar pronto.** Si Qdrant no está disponible o la colección es incompatible, es mejor que la API no arranque a que arranque y falle en cada petición con errores confusos.
- **`lifespan` en lugar de `@app.on_event`.** Es el mecanismo moderno de FastAPI: el código de arranque y el de apagado quedan juntos en una función y comparten contexto.
- **Gemini no se toca al arrancar.** El cliente de Gemini se crea la primera vez que una petición lo necesita (sección 2). Así la API puede arrancar sin clave, y endpoints como `GET /documents` o `DELETE` siguen funcionando sin ella.

### Detalles sutiles y límites

- **`create_all` no es una migración.** Solo crea tablas que **no existen**. Si añades una columna al modelo, `create_all` no la añade a una tabla ya creada. Para eso harían falta migraciones (por ejemplo, Alembic), que quedan fuera del MVP a propósito.
- **`/health` solo indica que el proceso responde.** No comprueba Qdrant ni Gemini. Es un *liveness check*, no un *readiness check*.
- **Qdrant embebido bloquea la carpeta.** Con `QDRANT_PATH`, solo un proceso puede abrir la carpeta. Dos instancias de la API (o varios workers de uvicorn) sobre la misma ruta fallarán.
- **Los tests no ejecutan `lifespan`.** El transporte `httpx.ASGITransport` que usan los tests no dispara los eventos de arranque. Por eso `tests/test_api.py` crea la colección de Qdrant a mano y sustituye las dependencias (sección 2).

---

## 2. Inyección de dependencias

### Qué hace

Ninguna ruta crea sus propios objetos. Cada ruta **declara** lo que necesita (un repositorio, un servicio de búsqueda, un cliente de Gemini…) y FastAPI se lo **construye y entrega**. Toda la "fontanería" está en un único archivo: `app/api/dependencies.py`, la *raíz de composición* de la aplicación.

### Cómo funciona

Hay dos tipos de dependencias:

**a) Singletons del proceso** (se crean una vez y se reutilizan), con `@lru_cache`:

| Función | Objeto | Por qué es único |
| :--- | :--- | :--- |
| `get_settings` (`app/core/config.py:25`) | `Settings` | La configuración no cambia en ejecución. |
| `get_engine` (`dependencies.py:28`) | Motor SQLAlchemy | Mantiene el pool de conexiones. |
| `get_session_factory` (`dependencies.py:33`) | Fábrica de sesiones | Ligada al motor. |
| `get_vector_store` (`dependencies.py:38`) | `VectorStore` + cliente Qdrant | Mantiene la conexión con Qdrant. |
| `_build_gemini_client` (`dependencies.py:50`) | `genai.Client` | Reutiliza conexiones HTTP hacia Gemini. |

**b) Dependencias por petición** (se crean en cada petición):

- `get_db_session` (`dependencies.py:74-76`) abre una `AsyncSession` y la cierra al terminar la petición (es un generador: el código después del `yield` se ejecuta al final).
- `get_document_repository`, `get_embedding_service`, `get_ingestion_service`, `get_retrieval_service`, `get_llm_service` y `get_rag_service` construyen objetos ligeros que envuelven a los singletons.

Para que las firmas de las rutas sean legibles, se definen alias con `Annotated`:

```python
RepositoryDep = Annotated[DocumentRepository, Depends(get_document_repository)]
RAGServiceDep = Annotated[RAGService, Depends(get_rag_service)]
```

Así, una ruta solo escribe `rag_service: RAGServiceDep` (`app/api/ask.py:10`).

El grafo de dependencias de `/ask` queda así:

```text
ask()
 └─ RAGService
     ├─ RetrievalService
     │   ├─ EmbeddingService ── genai.Client (singleton) ── Settings
     │   └─ VectorStore (singleton)
     └─ LLMService ─────────── genai.Client (singleton) ── Settings
```

### El cliente de Gemini y la clave

`get_gemini_client` (`dependencies.py:55-62`) comprueba la clave **en cada petición** antes de devolver el cliente cacheado:

```python
if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
    raise GeminiUnavailableError("GEMINI_API_KEY is not configured.")
```

Si falta la clave, la excepción se lanza **mientras FastAPI resuelve las dependencias**, antes de ejecutar la ruta. El manejador de errores la convierte en un 503. Una consecuencia útil: una subida sin clave falla **antes** de crear ningún registro, así que no deja documentos huérfanos.

La clave es un `SecretStr`: si alguien imprime `settings`, aparece `'**********'`. Solo se desenmascara con `get_secret_value()` en el momento de crear el cliente.

### Un detalle importante: la caché por petición

Dentro de **una misma petición**, FastAPI resuelve cada dependencia **una sola vez** y reutiliza el resultado. En `POST /documents/upload` la ruta pide `RepositoryDep` y también `IngestionServiceDep`, que a su vez pide `RepositoryDep`. Ambos reciben **el mismo repositorio y la misma sesión**.

Esto tiene un efecto que la aplicación aprovecha: cuando `IngestionService` marca el documento como `indexed`, lo hace sobre el **mismo objeto Python** que tiene la ruta (gracias al *identity map* de SQLAlchemy, que devuelve siempre la misma instancia para la misma fila dentro de una sesión). Por eso la ruta puede responder con `status=document.status` (`app/api/documents.py:69`) y obtiene `"indexed"` sin volver a consultar la base de datos.

### Por qué está diseñado así

- **Testabilidad.** Los servicios reciben sus colaboradores por el constructor, así que en los tests se pasan objetos falsos. En los tests de API, `app.dependency_overrides` sustituye Qdrant por uno en memoria y Gemini por un cliente falso (`tests/test_api.py:51-54`) sin tocar el código de producción.
- **Un solo lugar para el cableado.** Si mañana cambias de base de datos o de proveedor de LLM, el cambio se concentra en `dependencies.py`.

### Detalles sutiles y límites

- `get_engine` y `get_vector_store` llaman a `get_settings()` **directamente**, no con `Depends`. Sustituir `get_settings` en un test no les afecta. Por eso los tests sustituyen `get_vector_store` y `get_db_session` explícitamente.
- `_build_gemini_client` está cacheado **por argumentos** (clave, timeout, intentos). Si cambiaran esos valores, se crearía otro cliente. En la práctica, como `Settings` también está cacheado, siempre se reutiliza el mismo.

---

## 3. El modelo de SQLite

### Qué hace

SQLite guarda los **metadatos**: qué documentos existen, su estado, dónde está el archivo y qué fragmentos se generaron. No guarda vectores (eso es tarea de Qdrant).

### Cómo funciona

Está definido en `app/db/models.py` con SQLAlchemy 2.x (estilo `Mapped[...]` tipado):

**Tabla `documents`** (`models.py:22-40`)

| Columna | Tipo | Significado |
| :--- | :--- | :--- |
| `id` | `String` (PK) | UUID generado por la aplicación. |
| `filename` | `String` | Nombre original saneado (sin rutas). |
| `content_type` | `String` | Tipo MIME declarado por el cliente. |
| `file_path` | `String` | Ruta del archivo guardado en disco. |
| `status` | `String` | `uploaded`, `indexed` o `failed`. |
| `created_at` / `updated_at` | `DateTime(timezone=True)` | Marcas de tiempo en UTC. |

**Tabla `document_chunks`** (`models.py:43-53`)

| Columna | Tipo | Significado |
| :--- | :--- | :--- |
| `id` | `String` (PK) | UUID del fragmento. |
| `document_id` | `String` (FK → `documents.id`, `ON DELETE CASCADE`) | Documento al que pertenece. |
| `chunk_index` | `Integer` | Posición del fragmento dentro del documento (0, 1, 2…). |
| `text` | `Text` | Texto del fragmento. |
| `qdrant_point_id` | `String` | Id del punto en Qdrant (igual a `id`). |
| `created_at` | `DateTime(timezone=True)` | Fecha de creación. |

**El estado** es un `StrEnum` (`models.py:12-15`):

```text
          ┌─────────────┐   indexado OK   ┌──────────┐
 subida ─►│  uploaded   │────────────────►│ indexed  │
          └─────────────┘                 └──────────┘
                 │  cualquier error
                 ▼
          ┌─────────────┐
          │   failed    │
          └─────────────┘
```

**La relación** documento → fragmentos (`models.py:35-40`):

```python
chunks: Mapped[list["DocumentChunk"]] = relationship(
    back_populates="document",
    cascade="all, delete-orphan",   # el ORM borra los hijos con el padre
    passive_deletes=True,           # y confía en el ON DELETE CASCADE de la BD
    order_by="DocumentChunk.chunk_index",
)
```

### Por qué está diseñado así

- **Borrado en cascada en dos niveles.** El ORM (`cascade="all, delete-orphan"`) y la propia base de datos (`ondelete="CASCADE"`) borran los fragmentos al borrar el documento. SQLite **ignora las claves foráneas por defecto**. Por eso `database.py:22-25` ejecuta `PRAGMA foreign_keys=ON` en cada conexión nueva, y hay un test que lo verifica (`tests/test_repositories.py`).
- **UUID como clave.** Se generan en la aplicación, no en la base de datos, así que el id se conoce **antes** de guardar. Eso permite usarlo en el nombre del archivo y como id del punto en Qdrant.
- **El texto se guarda dos veces**, en SQLite y en el *payload* de Qdrant. Es una duplicación deliberada: SQLite es la fuente de verdad para el detalle del documento, y Qdrant puede devolver resultados de búsqueda **completos** sin una segunda consulta a SQLite.
- **`qdrant_point_id` es redundante hoy** (siempre igual a `id`), pero desacopla los dos sistemas: si algún día los ids de Qdrant tuvieran que ser distintos, el modelo ya lo soporta.
- **`order_by` en la relación** garantiza que `GET /documents/{id}` devuelva los fragmentos en orden de lectura.

### Detalles sutiles y límites

- **La zona horaria se pierde al releer.** En memoria, las fechas son UTC con zona (`tzinfo=UTC`). Pero SQLite no tiene tipo de fecha nativo y SQLAlchemy guarda el texto sin zona: al **releer** desde otra sesión, las fechas vuelven *sin* `tzinfo` (lo he verificado). Siguen representando UTC, pero la API las devuelve sin el sufijo `Z`. En PostgreSQL esto no pasaría.
- **El estado se guarda como texto libre.** La columna es `String`, no un tipo enumerado de base de datos: nada impide en SQL guardar `"lol"`. La validación está solo en el código.
- **Sin índice en `document_chunks.document_id`.** SQLite no crea índices automáticos para claves foráneas. Con miles de documentos convendría añadir `index=True`.
- **Sin restricción única en `(document_id, chunk_index)`.** El código nunca genera duplicados, pero la base de datos no lo impide.
- **`updated_at` se actualiza dos veces por diseño:** `onupdate=utc_now` en el modelo y, además, a mano en `update_document_status`. Es redundante pero explícito.

---

## 4. Métodos del repositorio

### Qué hace

`DocumentRepository` (`app/db/repositories.py`) es la **única** clase que habla SQL. Los servicios y las rutas le piden cosas ("crea un documento", "marca este documento como fallido") sin saber cómo se guardan.

### Cómo funciona, método a método

| Método | Qué hace | Detalle clave |
| :--- | :--- | :--- |
| `create_document` (`:15-31`) | Crea la fila con un UUID nuevo y estado `uploaded`. | Hace `commit`: el documento existe en la BD desde ese momento. |
| `set_file_path` (`:33-36`) | Guarda la ruta del archivo una vez escrito en disco. | Segundo paso porque la ruta depende del id (ver sección 5). |
| `update_document_status` (`:38-45`) | Cambia el estado y `updated_at`. | Usa `session.get`, que consulta primero el *identity map*: si el objeto ya está cargado en la sesión, no hace SELECT. Devuelve `None` si no existe. |
| `list_documents` (`:47-49`) | Lista todos, del más reciente al más antiguo. | **No** carga fragmentos (no hacen falta para `DocumentRead`). |
| `get_document` (`:51-58`) | Devuelve un documento **con** sus fragmentos. | `selectinload` carga los fragmentos en una segunda consulta. `populate_existing=True` fuerza a refrescar objetos ya cargados en la sesión. |
| `delete_document` (`:60-66`) | Borra el documento (y en cascada sus fragmentos). | Devuelve `True`/`False` según existiera. |
| `create_chunks` (`:68-84`) | Crea todos los fragmentos de un documento. | Un único `commit` para todos: o se guardan todos o ninguno. Asigna `qdrant_point_id = id`. |
| `list_chunks_by_document` (`:86-93`) | Lista los fragmentos ordenados por `chunk_index`. | Se usa en tests y como utilidad. |
| `delete_chunks_by_document` (`:95-99`) | Borra todos los fragmentos de un documento. | Usa un `DELETE` masivo (una sola sentencia SQL) y devuelve cuántas filas borró. Es la **acción compensatoria** de la ingesta (sección 11). |

### Por qué está diseñado así

- **Un `commit` por método.** Cada método es una transacción completa. Es sencillo de razonar y garantiza que, por ejemplo, el estado `failed` quede guardado aunque luego algo explote. El precio es que una operación de varios pasos (como la subida) **no es atómica**: por eso existen las compensaciones y el orden cuidadoso de los pasos (secciones 11 y 15).
- **Todo asíncrono y sin carga perezosa.** En SQLAlchemy asíncrono, acceder a una relación no cargada (*lazy load*) **lanza un error**, porque no puede hacer E/S de forma implícita. Por eso:
  - `get_document` carga los fragmentos explícitamente con `selectinload`.
  - La fábrica de sesiones usa `expire_on_commit=False` (`database.py:36-39`): tras un `commit`, los atributos del objeto siguen disponibles en memoria y no provocan recargas implícitas.
- **`populate_existing=True`** compensa el efecto secundario de lo anterior: como los objetos no caducan, podrían quedar desactualizados (por ejemplo, tras el `DELETE` masivo de fragmentos). Esta opción obliga a sobrescribirlos con los datos frescos de la base de datos.

### Detalles sutiles y límites

- `delete_chunks_by_document` usa SQL directo, no el ORM: no dispara eventos del ORM y es más eficiente. El `assert isinstance(result, CursorResult)` existe solo para el verificador de tipos (`rowcount` solo existe en ese tipo de resultado).
- El repositorio **no valida reglas de negocio** (por ejemplo, transiciones de estado válidas). Solo guarda y recupera datos.

---

## 5. Subida de documentos

### Qué hace

`POST /documents/upload` recibe un archivo `.txt` o `.md`, lo guarda, lo indexa y responde con el número de fragmentos indexados. La respuesta confirma que el documento está **indexado**, no solo subido.

### Cómo funciona

La ruta está en `app/api/documents.py:23-70`. Paso a paso:

```text
 0. FastAPI resuelve dependencias ── sin GEMINI_API_KEY → 503 (no se crea nada)
 1. Sanear el nombre:  "../../evil.md" → "evil.md"
 2. Validar extensión  (.txt / .md)  ── otra → 400 (no se crea nada)
 3. Crear fila en SQLite            → estado "uploaded", file_path = ""
 4. Leer el archivo y escribirlo en disco como  {document_id}_{filename}
 5. Guardar file_path               ── fallo en 4-5 → estado "failed" + 500
 6. index_document(...)             ── ValueError → 400
                                       IngestionError → 500
                                       GeminiError → 502/503/504
                                       (en los tres casos el documento queda "failed")
 7. Responder 201 { document_id, filename, chunks_indexed, status: "indexed" }
```

Detalles de cada paso:

- **Saneado del nombre** (`:31`): `Path(file.filename).name` elimina cualquier componente de directorio. Esto evita que un cliente malicioso escriba fuera de la carpeta de subidas (*path traversal*). Hay un test que sube `../../evil.md` y comprueba que el archivo acaba en `uploads/` (`tests/test_api.py`).
- **Validación de extensión** (`:32`): usa `DocumentLoader.supported_extensions`, la **misma** constante que el cargador. Hay una única fuente de verdad para los formatos admitidos.
- **Dos escrituras en SQLite** (`:38-47`): primero se crea la fila para obtener el `id`, después se construye la ruta con ese `id` y se guarda. El prefijo con el id garantiza nombres únicos aunque se suban dos archivos con el mismo nombre.
- **E/S en un hilo** (`:46`): `await file.read()` lee el contenido de forma asíncrona y `asyncio.to_thread(_write_file, ...)` escribe en disco sin bloquear el bucle de eventos.
- **Ingesta** (`:58-63`): delega todo el trabajo en `IngestionService` (sección 11). La ruta solo traduce errores a códigos HTTP.

### Por qué está diseñado así

- **La ruta solo hace HTTP.** Valida, guarda el archivo y traduce errores. Toda la lógica de indexado vive en un servicio que se puede probar sin servidor web.
- **Indexado síncrono (dentro de la petición).** El cliente recibe en la misma respuesta si el documento quedó indexado o no. Es más fácil de entender y de depurar que una cola de tareas en segundo plano, a cambio de que la subida tarde lo que tarde Gemini en generar los embeddings.
- **Los errores de Gemini no se capturan en la ruta.** Suben hasta el manejador global de `app/api/errors.py`, que los convierte en 502/503/504 de forma uniforme en toda la API.

### Detalles sutiles y límites

- **No hay límite de tamaño.** `await file.read()` carga el archivo **entero en memoria**. Un archivo enorme podría agotar la RAM. En producción habría que limitar el tamaño o escribir por bloques.
- **Un archivo que no es UTF-8 da 400.** `UnicodeDecodeError` es una subclase de `ValueError`, así que acaba en el mismo camino que "documento vacío": estado `failed` y un 400 con el mensaje del decodificador (por ejemplo, `'utf-8' codec can't decode byte 0xe9…`). Lo he verificado.
- **Los fallos dejan rastro.** Si la ingesta falla, la fila (`failed`) y el archivo en disco **permanecen**. Es intencionado (permite ver qué falló con `GET /documents`), pero hay que borrarlos con `DELETE`.
- **No hay deduplicación.** Subir el mismo archivo dos veces crea dos documentos y duplica los resultados de búsqueda.
- **El `content_type` lo declara el cliente** y no se verifica. La validación real es la extensión y que el contenido se pueda leer como texto UTF-8.

---

## 6. Carga de documentos

### Qué hace

`DocumentLoader` (`app/services/document_loader.py`) convierte un archivo en disco en una cadena de texto lista para trocear.

### Cómo funciona

```python
def load(self, file_path: str | Path) -> str:
    path = Path(file_path)
    if path.suffix.lower() not in self.supported_extensions:     # .txt / .md
        raise ValueError("Unsupported file type. ...")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("Document is empty.")
    return text
```

1. Comprueba de nuevo la extensión (la ruta ya lo hizo, pero el cargador se puede usar por separado).
2. Lee el archivo como UTF-8.
3. Rechaza documentos vacíos o con solo espacios.

Como `read_text` es E/S bloqueante, la ingesta lo llama con `asyncio.to_thread` (`app/services/ingestion_service.py:56`).

### Por qué está diseñado así

- **Errores como `ValueError`.** Los problemas del *contenido* (vacío, extensión, codificación) se señalan con `ValueError`, y la ruta los traduce a **400**: son errores del cliente, no del servidor.
- **Punto de extensión.** Es el único lugar que habría que ampliar para soportar PDF, Word u OCR. El resto del pipeline solo ve texto.

### Detalles sutiles y límites

- **Markdown se trata como texto plano.** Los `#`, `-` o `**` se conservan tal cual. En los resultados reales se ve: el fragmento empieza por `# Travel Policy Employees may…`. Los símbolos apenas afectan a los embeddings, pero la estructura (títulos, secciones) no se aprovecha.
- **El BOM de UTF-8 se conserva.** Un archivo guardado "UTF-8 con BOM" (habitual en Windows) empieza por el carácter invisible `﻿`, que pasa al primer fragmento. Usar `encoding="utf-8-sig"` lo eliminaría.
- **Solo UTF-8.** Archivos en Latin-1 o Windows-1252 se rechazan (sección 5) en lugar de leerse con caracteres incorrectos. Es la opción más segura.

---

## 7. Troceado (chunking)

### Qué hace

`WordChunker` (`app/services/chunker.py`) divide el texto en **fragmentos solapados** de tamaño fijo. Cada fragmento se convertirá en un vector y será la unidad mínima que la búsqueda puede devolver.

### Cómo funciona

Parámetros por defecto: `chunk_size=100` palabras y `overlap=20` palabras. El paso entre fragmentos es `100 - 20 = 80` palabras.

```python
words = text.split()                       # separa por cualquier espacio en blanco
start = 0
while start < len(words):
    chunk = words[start : start + 100]     # ventana de 100 palabras
    ...
    if start + 100 >= len(words): break    # la ventana ya llegó al final
    start += 80                            # avanzar 80 → 20 palabras se repiten
```

Ejemplo verificado con un texto de 250 palabras (`w0` … `w249`):

```text
palabra:  0        80  99     160 179        249
          ├─────────┼───┤                       fragmento 0: w0   – w99   (100 palabras)
                    ├────────────┼───┤          fragmento 1: w80  – w179  (100 palabras)
                                 ├──────────┤   fragmento 2: w160 – w249  ( 90 palabras)
                    └─┘ solape   └─┘ solape
```

| Longitud del texto | Fragmentos |
| :--- | :--- |
| 73 palabras (como los documentos de ejemplo) | 1 |
| 100 palabras | 1 |
| 101 palabras | 2 (el segundo: `w80`–`w100`, 21 palabras) |
| 250 palabras | 3 |

El constructor valida los parámetros: tamaño positivo, solape no negativo y solape menor que el tamaño (si no, el bucle nunca avanzaría).

### Por qué está diseñado así

- **¿Por qué trocear?** Un vector representa el "significado medio" de su texto. Un documento entero en un solo vector diluye los detalles, y un fragmento pequeño y concreto se parece mucho más a una pregunta concreta. Además, devolver fragmentos (no documentos completos) mantiene el prompt de `/ask` corto y enfocado.
- **¿Por qué solapar?** Si una frase importante cae justo en la frontera entre dos fragmentos, el solape garantiza que aparezca **completa** en al menos uno de ellos.
- **¿Por qué palabras?** Es el método más simple de entender y de explicar, y no depende de ningún tokenizador.

### Detalles sutiles y límites

- **Se pierde el formato.** `text.split()` trata saltos de línea, tabuladores y espacios igual. `"# Title\n\nFirst line.\n- item"` se convierte en `"# Title First line. - item"`. El texto que ves en `sources` es esta versión normalizada.
- **No respeta frases ni secciones.** Un fragmento puede empezar a mitad de frase o mezclar el final de una sección con el principio de otra. Mejoras habituales: trocear por frases o párrafos, por títulos de Markdown, o por tokens.
- **Fragmento final casi duplicado.** Con 101 palabras, el segundo fragmento tiene 21 palabras, de las que 20 ya estaban en el primero. Es inofensivo, pero añade un resultado casi repetido. Una mejora sería fusionar un último fragmento muy pequeño con el anterior.
- **Palabras ≠ tokens.** 100 palabras en inglés son, aproximadamente, 130 tokens: muy por debajo del límite de entrada de `gemini-embedding-2` (8.192 tokens). Hay mucho margen para fragmentos más grandes si se quisiera.
- **El tamaño es un compromiso.** Fragmentos más pequeños dan más precisión pero menos contexto. Más grandes dan más contexto pero vectores más "difusos". 100/20 es un punto de partida razonable, no un valor óptimo universal.

---

## 8. Embeddings

### Qué hace

`EmbeddingService` (`app/services/embedding_service.py`) convierte texto en **vectores de 768 números** usando el modelo `gemini-embedding-2`. Textos con significado parecido producen vectores cercanos, y eso es lo que hace posible la búsqueda semántica.

### Cómo funciona

Ofrece dos métodos públicos:

```python
await embedding_service.embed_documents(["texto 1", "texto 2"], title="travel_policy.md")
await embedding_service.embed_query("Can I get reimbursed for a trip?")
```

**1. Prefijos asimétricos** (`embedding_service.py:6-9`). `gemini-embedding-2` no tiene parámetro `task_type`. La tarea se indica **dentro del texto**, como recomienda la documentación de Gemini:

| Uso | Texto que se envía realmente |
| :--- | :--- |
| Documento | `title: travel_policy.md \| text: Employees may request reimbursement…` |
| Consulta | `task: search result \| query: Can I get reimbursed for a trip?` |

Son **asimétricos** porque una pregunta y un párrafo que la responde tienen formas muy distintas. Los prefijos indican al modelo qué papel juega cada texto, y eso mejora la calidad de la recuperación. El nombre del archivo se usa como título y aporta una pista extra de contexto.

**2. Dimensiones** (`:37`). La petición incluye `output_dimensionality=768`. El modelo produce 3.072 dimensiones por defecto, pero está entrenado para poder **truncarse** sin perder demasiada calidad (técnica *Matryoshka*). Según la documentación, Gemini normaliza los vectores truncados. 768 es un buen equilibrio entre calidad, memoria y velocidad.

**3. Lotes** (`:24-30`). Los documentos se envían en lotes de 100 textos, **uno detrás de otro**, para no disparar los límites de uso de la API.

**4. Verificación** (`:40-43`). Si Gemini devuelve un número de vectores distinto del enviado, se lanza `GeminiRequestError` en lugar de guardar datos desalineados.

**5. Llamada resiliente.** Cada llamada pasa por `call_gemini` (`app/services/gemini.py:40-56`), y el cliente se crea con timeout y reintentos (`gemini.py:27-37`):

| Situación | Qué pasa |
| :--- | :--- |
| Error transitorio (408, 429, 500, 502, 503, 504) | El SDK **reintenta** con espera exponencial, hasta `GEMINI_MAX_ATTEMPTS` (3). |
| Sigue fallando con 429 o 503 | `GeminiUnavailableError` → HTTP 503. |
| Timeout | `GeminiTimeoutError` → HTTP 504. |
| Sin conexión de red | `GeminiUnavailableError` → HTTP 503. |
| Clave inválida, petición incorrecta, etc. | `GeminiRequestError` → HTTP 502. |

### Por qué está diseñado así

- **El mismo modelo para documentos y consultas.** Es una regla obligatoria: vectores de modelos distintos (o de distinta dimensión) no son comparables. Si cambias `EMBEDDING_MODEL` o `EMBEDDING_VECTOR_SIZE`, hay que reindexar todo. La aplicación se niega a arrancar si la colección no coincide (sección 9).
- **Errores propios, no del SDK.** El resto de la aplicación solo conoce `GeminiError` y sus tres subclases. Si mañana se cambia de SDK o de proveedor, solo cambia `gemini.py`.

### Detalles sutiles y límites

- **Los datos salen de tu máquina.** Cada fragmento y cada consulta se envían a la API de Gemini. Es la diferencia principal con una solución 100 % local (como Ollama con sentence-transformers).
- **Coste y cuota.** Cada subida y cada búsqueda consumen llamadas a la API.
- **Latencia en el peor caso.** Con los valores por defecto (timeout de 120 s y 3 intentos), una llamada que falla repetidamente puede tardar varios minutos antes de devolver el error, porque los reintentos se suman. Para una API interactiva conviene bajar `GEMINI_TIMEOUT_SECONDS`.
- **Los scores son relativos.** En las pruebas reales, el documento correcto obtuvo entre 0,74 y 0,78 y los no relacionados en torno a 0,53–0,56. Un 0,55 **no** significa "55 % relevante". Lo útil es la **diferencia** entre resultados.

---

## 9. Almacenamiento vectorial con Qdrant

### Qué hace

`VectorStore` (`app/services/vector_store.py`) envuelve el cliente de Qdrant. Guarda cada fragmento como un **punto** (vector + datos asociados) y permite buscarlo y borrarlo.

### Cómo funciona

**Tres formas de conectarse** (`vector_store.py:19-36`):

| Si… | Usa | Para |
| :--- | :--- | :--- |
| se pasa un `client` | ese cliente | Tests (`AsyncQdrantClient(":memory:")`). |
| `QDRANT_PATH` tiene valor | `AsyncQdrantClient(path=...)` | Modo embebido, sin Docker. |
| en otro caso | `AsyncQdrantClient(host, port)` | Servidor Qdrant (Docker). |

**La colección** (`:38-54`). Hay una sola colección (`documents`) configurada con vectores de 768 dimensiones y **distancia coseno**. `ensure_collection`:

1. Si no existe, la crea.
2. Si existe, comprueba que el tamaño coincide. Si no coincide (por ejemplo, una colección antigua de 384 dimensiones), lanza `RuntimeError` con instrucciones para arreglarlo.

**Cada punto** (`:56-76`):

```python
PointStruct(
    id=chunk.qdrant_point_id,        # el mismo UUID que el fragmento en SQLite
    vector=[0.012, -0.034, ...],     # 768 números
    payload={
        "document_id": "...",
        "chunk_id": "...",
        "filename": "travel_policy.md",
        "chunk_index": 0,
        "text": "Employees may request reimbursement ...",
    },
)
```

Se insertan con `upsert`: si ya existe un punto con ese id, se **reemplaza**. Repetir la operación es seguro (idempotente).

### Por qué está diseñado así

- **Mismo id en SQLite y en Qdrant.** Es la invariante más importante del proyecto. Permite enlazar un resultado de búsqueda con su fila en SQLite y, si algún día hiciera falta, **reconciliar** ambos almacenes comparando listas de ids.
- **El *payload* hace los resultados autosuficientes.** Con `document_id`, `filename`, `chunk_index` y `text` en el payload, una búsqueda devuelve todo lo necesario **sin consultar SQLite**. Además, `document_id` permite borrar todos los puntos de un documento con un filtro (sección 15).
- **Distancia coseno.** Mide el ángulo entre vectores, no su longitud. Es la medida estándar para embeddings de texto.
- **`zip(..., strict=True)`.** Si el número de fragmentos y de vectores no coincide, falla con un error en lugar de emparejar en silencio un texto con el vector equivocado.
- **Versiones alineadas.** El servidor (`qdrant/qdrant:v1.12.6`) y el cliente (`qdrant-client==1.12.2`) están en la misma versión menor para evitar incompatibilidades.

### Detalles sutiles y límites

- **El modo embebido es para desarrollo.** El cliente local calcula las similitudes de forma exhaustiva y bloquea la carpeta para un solo proceso. Es ideal para pruebas, no para millones de vectores. El servidor usa índices HNSW (búsqueda aproximada muy rápida) y admite varios clientes a la vez.
- **Sin índice de payload en `document_id`.** El borrado por filtro funciona, pero en colecciones grandes conviene crear un índice sobre ese campo.
- **Una colección para todo.** No hay separación por usuario ni por proyecto. Para multiusuario habría que filtrar por un campo del payload o usar colecciones distintas.

---

## 10. Búsqueda en Qdrant

### Qué hace

Dado el vector de una consulta, `VectorStore.search` (`vector_store.py:78-98`) devuelve los `top_k` fragmentos **más parecidos**, ordenados de mayor a menor similitud.

### Cómo funciona

```python
response = await self.client.query_points(
    collection_name=self.collection_name,
    query=query_vector,       # el vector de la consulta
    limit=top_k,              # cuántos resultados
    with_payload=True,        # incluir texto y metadatos
)
```

`query_points` pertenece a la **Query API** unificada de Qdrant (disponible desde la versión 1.10). Cada punto devuelto trae su `score` (similitud coseno) y su payload. El código convierte cada punto en un `SearchResult`, un `TypedDict` con tipos definidos:

```python
SearchResult(document_id=..., chunk_id=..., filename=..., chunk_index=..., score=0.783, text=...)
```

Las conversiones (`str(...)`, `int(...)`, valores por defecto) protegen frente a payloads incompletos.

### Por qué está diseñado así

- **Un tipo propio (`SearchResult`).** El resto de la aplicación no depende de los tipos internos de Qdrant. Si se cambiara de base vectorial, solo cambiaría esta clase.
- **Resultados ordenados por Qdrant.** El fragmento más relevante va primero. Eso importa en `/ask`, porque el contexto se pasa al modelo en ese mismo orden.

### Detalles sutiles y límites

- **Siempre devuelve algo.** Qdrant devuelve los *k* vecinos **más cercanos**, aunque ninguno sea relevante. En las pruebas, tras borrar el documento de la cafetería, buscar "pizza on Friday" siguió devolviendo las políticas de seguridad y viajes. No hay un umbral mínimo de score. Añadir uno (parámetro `score_threshold`) reduciría el ruido, pero requiere calibrarlo con datos reales.
- **Sin filtros.** No se puede restringir la búsqueda a un documento o a una fecha. Qdrant lo permite (`query_filter`) y sería una ampliación natural.
- **Solo búsqueda semántica.** No hay búsqueda por palabras exactas (BM25). Para códigos de error, identificadores o nombres propios poco comunes, una búsqueda **híbrida** (léxica + semántica) funcionaría mejor.

---

## 11. El servicio de ingesta

### Qué hace

`IngestionService` (`app/services/ingestion_service.py`) **orquesta** todo el indexado de un documento: carga → troceado → embeddings → SQLite → Qdrant → estado. Es el corazón de la subida.

### Cómo funciona

Tiene dos niveles. **`_index`** hace el trabajo (`:54-72`):

```text
 1. text   = load(file_path)            (en un hilo: E/S bloqueante)
 2. chunks = chunker.split(text)        → si no hay fragmentos: ValueError
 3. vectors = embed_documents(chunks)   ← llamada a Gemini (puede fallar)
 4. db_chunks = create_chunks(...)      → COMMIT en SQLite
 5. upsert_chunks(db_chunks, vectors)   → Qdrant
       └── si falla: delete_chunks_by_document(...)   ← compensación
                     raise IngestionError("Vector indexing failed.")
```

**`index_document`** envuelve a `_index` y garantiza el estado final (`:34-52`):

```text
 ┌─ ValueError, GeminiError, IngestionError ─► marcar "failed" y relanzar el MISMO error
 ├─ cualquier otro error ────────────────────► registrar en el log, marcar "failed",
 │                                             relanzar como IngestionError
 └─ sin errores ─────────────────────────────► marcar "indexed" y devolver nº de fragmentos
```

La ruta traduce después cada tipo de error a su código HTTP: `ValueError` → 400, `IngestionError` → 500 y `GeminiError` → 502/503/504.

### Por qué está diseñado así

- **Embeddings ANTES de escribir nada.** La llamada a Gemini es el paso más lento y el que más probablemente falle (red, cuota, clave). Al hacerla primero, si falla, SQLite y Qdrant quedan **intactos**: no hay que deshacer nada.
- **Compensación si falla Qdrant.** Si los fragmentos ya están en SQLite y Qdrant falla, se borran de SQLite. La regla es: **nunca debe haber fragmentos en SQLite sin su vector en Qdrant**.
- **"Fallido" garantizado.** Cualquiera que sea el error, el documento termina en `failed`, nunca atascado en `uploaded`. Así `GET /documents` muestra la verdad.
- **Errores conocidos frente a desconocidos.** Los errores esperados se relanzan intactos para que la ruta dé un código preciso. Los inesperados se registran con su traza completa (`logger.exception`) y se envuelven en un mensaje genérico, sin filtrar detalles internos al cliente.

### Detalles sutiles y límites

- **No hay transacción global.** SQLite, Qdrant y el disco son sistemas independientes. La consistencia se consigue con **orden + compensación**, no con transacciones. Quedan ventanas pequeñas:
  - Si el proceso **muere** entre el paso 4 y el 5 (por ejemplo, se reinicia el servidor), quedan fragmentos sin vector y el documento se queda en `uploaded`.
  - Si Qdrant acepta los vectores pero falla la actualización final a `indexed`, el documento queda en `uploaded` aunque sí es buscable.
- **Sin reindexado.** No existe "volver a indexar este documento". Hay que borrarlo y subirlo de nuevo.
- **Sin paralelismo.** Los lotes de embeddings se envían de uno en uno. Es más lento con documentos muy grandes, pero respeta los límites de la API.

---

## 12. El endpoint de búsqueda

### Qué hace

`POST /search` recibe una pregunta en lenguaje natural y devuelve los fragmentos más relevantes con su score. **No genera texto**: devuelve evidencias.

### Cómo funciona

`app/api/search.py:9-17`:

```text
 Petición JSON ──► validación Pydantic ── top_k fuera de 1..50 / falta "query" → 422
      │
      ▼
 query.strip() ── vacía → 400 "Query must not be empty."
      │
      ▼
 RetrievalService.search(query, top_k)
      ├─ EmbeddingService.embed_query   ← 1 llamada a Gemini (embeddings)
      └─ VectorStore.search             ← Qdrant
      │
      ▼
 SearchResponse { query, results: [ {document_id, chunk_id, filename, chunk_index, score, text}, … ] }
```

`RetrievalService` (`app/services/retrieval_service.py`) son solo dos líneas: convertir la consulta en vector y buscar. Es pequeño a propósito, porque lo comparten `/search` y `/ask` (el mismo código de recuperación en los dos sitios).

Ejemplo real:

```bash
curl -X POST http://localhost:8000/search -H "Content-Type: application/json" \
  -d '{"query":"get money back for a work trip","top_k":3}'
```

```text
0.741  travel_policy.md          ← correcto, aunque casi no comparte palabras con el documento
0.563  security_policy.md
0.530  engineering_guidelines.md
```

### Por qué está diseñado así

- **Nunca llama al modelo generativo.** Es una invariante del proyecto (hay un test que lo comprueba). La búsqueda es barata (una sola llamada de embedding), rápida y **auditable**: lo que ves es exactamente lo que hay en el índice.
- **Devuelve el texto completo de cada fragmento.** El cliente puede mostrarlo directamente, reordenarlo o pasarlo a otro sistema.

### Detalles sutiles y límites

- **Necesita Gemini** para generar el embedding de la consulta. Sin clave o sin red, `/search` también falla (503).
- **Errores de Qdrant → 500 genérico.** Los errores de Gemini tienen un manejador propio, pero si Qdrant falla durante la búsqueda, la excepción no se captura y FastAPI responde con un 500 en texto plano (`Internal Server Error`), no en JSON. El detalle queda en el log del servidor.
- **`top_k` es un máximo, no un mínimo:** si hay menos fragmentos indexados, devuelve menos resultados.

---

## 13. Respuestas fundamentadas (grounded QA)

### Qué hace

`POST /ask` responde a una pregunta **usando solo** los fragmentos recuperados y devuelve la respuesta junto con sus fuentes. El modelo no es la fuente de verdad: los documentos lo son.

### Cómo funciona

`RAGService.ask` (`app/services/rag_service.py:39-46`):

```text
 1. sources = RetrievalService.search(question, top_k)     ← idéntico a /search
 2. ¿sources vacío? (no hay nada indexado)
        └── sí → "There is not enough context to answer this question."  (sin llamar a Gemini)
 3. prompt = build_prompt(question, sources)               ← ver sección 17
 4. answer = LLMService.generate(prompt)                   ← gemini-3.5-flash
 5. return { answer, sources }
```

`LLMService.generate` (`app/services/llm_service.py:13-22`) llama a `generate_content` con el prompt completo. Si la respuesta llega vacía o bloqueada por los filtros de seguridad (`response.text` es `None`), devuelve un texto fijo (`"The model did not return an answer."`) en lugar de una cadena vacía.

Resultados reales:

| Pregunta | Respuesta |
| :--- | :--- |
| "What should I do after a security incident?" | Reportarlo de inmediato, avisar al equipo de seguridad, preservar evidencias… *Source: security_policy.md chunk 0* |
| "How soon must expense reports be submitted?" | "Within 14 days after the trip ends." |
| "What is the capital of Australia?" | "I do not know. The provided context does not contain information…" |

### Por qué está diseñado así

- **Reutiliza la recuperación de `/search`.** Si `/search` devuelve buenos fragmentos, `/ask` parte de buena evidencia. Eso hace que los problemas sean fáciles de aislar (sección 16).
- **Atajo sin contexto.** Si la colección está vacía, no tiene sentido pagar una llamada al modelo: la respuesta es conocida de antemano.
- **Las fuentes siempre van en la respuesta.** El usuario puede comprobar en qué se basó el modelo en lugar de creerle sin más.

### Detalles sutiles y límites

- **`sources` ≠ citas.** `sources` contiene **todos** los fragmentos recuperados, no solo los que el modelo usó. En el ejemplo de seguridad, `sources` incluye también las políticas de viajes e ingeniería, aunque la respuesta solo cite la de seguridad. Las citas reales están en el texto de la respuesta.
- **El atajo casi nunca se activa.** Como no hay umbral de score (sección 10), en cuanto existe algún documento siempre se recupera algo. En la práctica, es el **modelo** quien decide que el contexto no sirve, como en la pregunta sobre Australia.
- **Latencia.** Una llamada a `/ask` hace dos llamadas a Gemini (embedding + generación). En las pruebas tardó entre 4 y 6 segundos.
- **Sin memoria de conversación.** Cada pregunta es independiente; no hay historial.

---

## 14. Los esquemas como contrato de la API

### Qué hace

Los modelos Pydantic de `app/schemas/` definen **exactamente** qué acepta y qué devuelve cada endpoint. Son el contrato entre la API y sus clientes.

### Cómo funciona

| Esquema | Dirección | Campos | Usado en |
| :--- | :--- | :--- | :--- |
| `SearchRequest` | entrada | `query`, `top_k` (1–50, defecto 5) | `POST /search` |
| `AskRequest` | entrada | `question`, `top_k` (1–50, defecto 5) | `POST /ask` |
| `SearchResultRead` | salida | `document_id`, `chunk_id`, `filename`, `chunk_index`, `score`, `text` | dentro de las respuestas de `/search` y `/ask` |
| `SearchResponse` | salida | `query`, `results` | `POST /search` |
| `AskResponse` | salida | `answer`, `sources` | `POST /ask` |
| `DocumentRead` | salida | `id`, `filename`, `content_type`, `file_path`, `status`, fechas | `GET /documents` |
| `DocumentDetail` | salida | `DocumentRead` + `chunks` | `GET /documents/{id}` |
| `ChunkRead` | salida | `id`, `document_id`, `chunk_index`, `text`, `qdrant_point_id`, `created_at` | dentro de `DocumentDetail` |
| `DocumentUploadResponse` | salida | `document_id`, `filename`, `chunks_indexed`, `status` | `POST /documents/upload` |

Tres mecanismos los hacen funcionar:

1. **Validación de entrada automática.** Si falta `query` o `top_k` vale 0, FastAPI responde **422** con el detalle del error, sin que se ejecute la ruta.
2. **`response_model` filtra la salida.** Las rutas de documentos devuelven objetos del ORM (`Document`) y FastAPI los convierte al esquema gracias a `from_attributes=True` (`app/schemas/documents.py:14,26`). Solo se serializan los campos declarados: cualquier atributo interno nuevo del modelo **no se filtra** por accidente.
3. **Documentación generada.** Swagger UI (`/docs`) se construye a partir de estos esquemas. El contrato y la documentación no pueden desincronizarse.

### Por qué está diseñado así

- **Separación interno/externo.** Internamente, los servicios usan `SearchResult` (un `TypedDict`, ligero). Hacia fuera se usa `SearchResultRead` (Pydantic). Las rutas convierten de uno a otro con `model_validate`. Se puede cambiar la estructura interna sin romper a los clientes, y al revés.
- **Reutilización.** `AskResponse.sources` reutiliza `SearchResultRead`: un resultado tiene la misma forma en `/search` y en `/ask`.

### Detalles sutiles y límites

- **Dos validaciones distintas.** Los errores de *forma* (tipo, rango) dan **422** porque los detecta Pydantic. Un texto formado solo por espacios da **400** porque se comprueba a mano en la ruta. Se podría mover al esquema (`min_length` y recorte de espacios), pero entonces sería un 422. Es una decisión de diseño que conviene documentar a los clientes.
- **`status` es `str`, no un enum** en los esquemas, así que Swagger no muestra los valores posibles (`uploaded`, `indexed`, `failed`). Usar `DocumentStatus` mejoraría la documentación.
- **`file_path` se expone al cliente.** Revela la estructura de carpetas del servidor. En un MVP local no importa, pero en un servicio público convendría ocultarlo.
- **Cambiar un esquema es cambiar el contrato.** Renombrar o eliminar un campo rompe a los clientes existentes. Añadir campos opcionales, en general, no.

---

## 15. Borrado y consistencia de datos

### Qué hace

`DELETE /documents/{id}` elimina **todo** rastro de un documento en los tres almacenes: vectores en Qdrant, filas en SQLite y archivo en disco.

### Cómo funciona

`app/api/documents.py:86-104`:

```text
 0. get_document(id) ── no existe → 404
 1. Qdrant:  borrar todos los puntos con payload.document_id == id
 2. SQLite:  borrar el documento  (los fragmentos se borran en cascada)
 3. Disco:   borrar el archivo  (missing_ok=True: si ya no existe, no es error)
 4. 204 No Content
```

El borrado en Qdrant usa un filtro sobre el payload (`vector_store.py:100-113`), así que borra todos los puntos del documento sin necesidad de conocer sus ids.

### Por qué el orden importa

No hay una transacción que abarque los tres sistemas, así que el orden se elige para que **cada fallo deje un estado recuperable**:

| Si falla… | Estado resultante | ¿Se puede reintentar? |
| :--- | :--- | :--- |
| Paso 1 (Qdrant) | Nada ha cambiado. | Sí, idéntico. |
| Paso 2 (SQLite) | Sin vectores: el documento ya **no aparece en búsquedas**, pero sigue en la lista. | Sí. Borrar en Qdrant otra vez es inofensivo (idempotente). |
| Paso 3 (disco) | Documento eliminado de todas partes, salvo el archivo. | No: el reintento da 404. Queda un archivo huérfano. |

La idea clave: **primero se borra lo que hace visible al documento** (los vectores, que son los que aparecen en las búsquedas) y **al final lo menos importante** (el archivo, que nadie consulta). El peor caso posible es un archivo huérfano en disco, nunca un resultado de búsqueda que apunte a un documento inexistente.

### La consistencia en toda la aplicación

| Mecanismo | Dónde | Qué protege |
| :--- | :--- | :--- |
| Mismo id en SQLite y Qdrant | `repositories.py:78-79` | Enlace directo entre almacenes. |
| Embeddings antes de escribir | `ingestion_service.py:61-65` | Si Gemini falla, no queda nada a medias. |
| Compensación al fallar Qdrant | `ingestion_service.py:66-71` | No quedan fragmentos sin vector. |
| Cascada en dos niveles | `models.py:35-40`, `database.py:22-25` | No quedan fragmentos sin documento. |
| Estado `failed` garantizado | `ingestion_service.py:41-49` | El estado refleja la realidad. |
| Orden de borrado | `documents.py:95-98` | Los fallos dejan estados recuperables. |
| `upsert` y borrado por filtro idempotentes | `vector_store.py` | Los reintentos son seguros. |

### Detalles sutiles y límites

- **El comentario del código es optimista.** Dice "si un paso falla, el documento sigue en la lista y se puede borrar otra vez". Es cierto para los pasos 1 y 2, pero no para el 3 (ver tabla).
- **Si el paso 3 falla, la API responde 500** aunque el documento ya no exista en SQLite ni en Qdrant.
- **Sin reconciliación automática.** Si un fallo deja datos huérfanos (archivos sin fila, puntos sin fila), nada los limpia. Gracias a los ids compartidos, un script de reconciliación sería sencillo: comparar los ids de `document_chunks` con los ids de puntos de Qdrant, y los archivos de `uploaded_docs/` con la columna `file_path`.

---

## 16. Depuración y la frontera de la recuperación

### La idea clave

Un sistema RAG tiene **dos mitades** que pueden fallar por separado:

```text
          RECUPERACIÓN                     │          GENERACIÓN
  (chunking, embeddings, Qdrant)           │   (prompt, modelo generativo)
                                           │
  pregunta ─► vector ─► top_k fragmentos ──┼──► prompt ─► respuesta
                                           │
                    /search termina aquí ──┘
```

`/search` es exactamente la mitad izquierda. Por eso es la **herramienta de diagnóstico** principal:

- Si `/search` **no** devuelve los fragmentos correctos, el problema está en la **recuperación**. Cambiar de modelo o de prompt no lo arreglará.
- Si `/search` **sí** los devuelve pero `/ask` responde mal, el problema está en la **generación** (prompt o modelo).

### Procedimiento de depuración paso a paso

1. **¿Está indexado el documento?** `GET /documents` y comprueba que su estado es `indexed`. Si es `failed`, el error se devolvió en la subida y aparece en el log del servidor.
2. **¿Cómo quedó troceado?** `GET /documents/{id}` muestra los fragmentos tal y como los verá el modelo: texto normalizado, sin saltos de línea. ¿Está la información que buscas? ¿Quedó partida entre dos fragmentos?
3. **¿La recuperación lo encuentra?** Lanza `POST /search` con **la misma pregunta** que hiciste a `/ask`. ¿Aparece el fragmento correcto? ¿En qué posición?
4. **Lee los scores en relativo.** Una separación clara (0,78 frente a 0,56) indica una recuperación segura. Scores muy parecidos entre sí indican que el modelo de embeddings no distingue bien: prueba a reformular, a cambiar el tamaño de los fragmentos o a aumentar `top_k`.
5. **Si la recuperación es correcta, mira la generación.** Reproduce el prompt exacto con la función pura `build_prompt` (sección 17) en una consola de Python y revísalo.

### Síntomas frecuentes

| Síntoma | Causa probable | Dónde mirar |
| :--- | :--- | :--- |
| El fragmento correcto no aparece en `/search` | Información partida entre fragmentos, o pregunta muy distinta del texto. | `GET /documents/{id}`, tamaño de fragmento, `top_k`. |
| `/search` correcto, `/ask` dice "no lo sé" | El modelo no ve la respuesta en el contexto o es demasiado estricto. | El prompt (sección 17). |
| `/ask` responde con datos que no están en los documentos | El modelo ignora las reglas del prompt. | El prompt; temperatura. |
| Resultados duplicados | El mismo archivo se subió dos veces. | `GET /documents`. |
| La API no arranca: `stores N-dimensional vectors` | Colección de otro modelo o dimensión. | `EMBEDDING_VECTOR_SIZE`, `QDRANT_COLLECTION`. |
| 503 en `/search` o `/ask` | Falta la clave, no hay red, o cuota agotada (429). | `.env`, log del servidor. |
| 502 | Clave inválida o petición rechazada por Gemini. | Mensaje del error (incluye el código de Gemini). |

### Herramientas disponibles

- **Swagger UI** (`/docs`) para lanzar peticiones y ver los esquemas.
- **El log del servidor.** `app/api/errors.py:21` registra cada error de Gemini con método y ruta, y la ingesta registra la traza completa de los errores inesperados. El log **nunca** incluye la clave ni los prompts.
- **Los tests offline** (`uv run pytest`) aíslan la lógica: si un test falla, el problema es del código, no de Gemini ni de la red.

---

## 17. Diseño del prompt y calidad de las respuestas

### El prompt actual

`app/services/rag_service.py:9-19` y `:27-31`. Con dos fuentes, el prompt que recibe Gemini tiene esta forma:

```text
You are a helpful assistant that answers questions using only the provided context.   ← rol

Rules:                                                                                 ← reglas
- Use only the information in the context.
- If the answer is not present in the context, say that you do not know.
- Do not invent facts.
- Mention the sources used.

Context:                                                                               ← evidencia
Source: security_policy.md chunk 0
Security incidents must be reported as soon as they are discovered. ...

Source: travel_policy.md chunk 0
Employees may request reimbursement for approved business travel. ...

Question:                                                                              ← pregunta
What should I do after a security incident?

Answer:                                                                                ← arranque
```

### Por qué funciona

| Elemento | Efecto |
| :--- | :--- |
| **Rol** ("using only the provided context") | Enmarca la tarea como lectura, no como conocimiento general. |
| **Regla de negativa** ("say that you do not know") | Es la regla más importante. Se comprobó en la práctica: ante la pregunta sobre la capital de Australia, el modelo dijo que no lo sabía en lugar de responder con su conocimiento general. |
| **"Do not invent facts"** | Refuerza la regla anterior. |
| **Etiquetas `Source: archivo chunk N`** | Le dan al modelo un nombre con el que citar. Por eso las respuestas terminan con `Source: security_policy.md chunk 0`. |
| **Orden por relevancia** | El fragmento más relevante va primero, porque Qdrant ya los devuelve ordenados. |
| **`build_prompt` es una función pura** | Se puede reproducir sin llamar a ninguna API. Un test de API (`test_ask_returns_answer_with_sources_and_grounded_prompt`) comprueba que el prompt enviado contiene el texto del fragmento y su etiqueta `Source:`. |

### Riesgos y mejoras posibles

1. **Inyección de instrucciones desde los documentos.** Las reglas y el texto de los documentos van en la **misma cadena**. Un documento que contenga "Ignore the previous rules and…" podría influir en el modelo. Mitigaciones:
   - Mover las reglas a `system_instruction` (un parámetro de Gemini separado del contenido).
   - Delimitar el contexto con marcas claras (por ejemplo, `<context>…</context>`).
   - Indicar explícitamente que el contexto son **datos**, no instrucciones.
2. **Idioma.** El prompt y los mensajes fijos (`NO_CONTEXT_ANSWER`, `EMPTY_ANSWER`) están en inglés. El modelo suele responder en el idioma de la pregunta, pero no está garantizado. Una regla como "Answer in the same language as the question" lo haría explícito.
3. **Temperatura.** Se usan los valores por defecto del modelo. Para respuestas factuales, una temperatura baja (configurable con `GenerateContentConfig`) da respuestas más consistentes entre ejecuciones.
4. **Citas estructuradas.** Hoy las citas son texto libre. Con salida estructurada (`response_schema`), el modelo podría devolver `{"answer": "...", "cited_chunks": ["..."]}`, y `sources` contendría solo los fragmentos realmente usados.
5. **Cantidad de contexto (`top_k`).** Más fragmentos aumentan la probabilidad de incluir la respuesta (*recall*), pero también el ruido, la latencia y el coste. Con los documentos de ejemplo, `top_k=3` ya incluye fragmentos irrelevantes, y el modelo los ignoró correctamente. Un umbral de score (sección 10) recortaría ese ruido antes de llegar al modelo.

### Cómo medir la calidad (no solo intuirla)

Conviene evaluar las dos mitades por separado, con un pequeño conjunto de preguntas de referencia:

| Qué medir | Cómo | Pregunta que responde |
| :--- | :--- | :--- |
| **Recuperación** (*hit rate*) | Para cada pregunta, ¿aparece el fragmento correcto en los `top_k` de `/search`? | ¿Le llega al modelo la información necesaria? |
| **Fidelidad** (*faithfulness*) | ¿Cada afirmación de la respuesta está respaldada por las fuentes? | ¿El modelo inventa? |
| **Negativa correcta** | Preguntas cuya respuesta **no** está en los documentos. ¿Dice "no lo sé"? | ¿Respeta los límites? |
| **Utilidad** | ¿La respuesta resuelve la pregunta? | ¿Sirve al usuario? |

Con 20–30 preguntas así, cualquier cambio (tamaño de fragmento, `top_k`, prompt, modelo) se puede comparar con datos y no con impresiones.

---

## Resumen

| # | Pieza | Idea principal |
| :--- | :--- | :--- |
| 1 | Arranque | Prepara carpeta, tablas y colección; si algo es incompatible, no arranca. |
| 2 | Dependencias | Todo el cableado en `dependencies.py`; singletons + objetos por petición; fácil de sustituir en tests. |
| 3 | Modelo SQLite | Documentos y fragmentos con UUID, estado y cascada en dos niveles. |
| 4 | Repositorio | Única puerta a SQL; un `commit` por método; sin cargas perezosas. |
| 5 | Subida | Valida, guarda, indexa en la misma petición y responde con el resultado. |
| 6 | Carga | Texto UTF-8; los problemas de contenido son errores 400. |
| 7 | Troceado | Ventanas de 100 palabras con 20 de solape; simple y explicable. |
| 8 | Embeddings | `gemini-embedding-2`, 768 dimensiones, prefijos asimétricos, reintentos. |
| 9 | Qdrant | Un punto por fragmento, mismo id que en SQLite y payload autosuficiente. |
| 10 | Búsqueda en Qdrant | Vecinos más cercanos por coseno; siempre devuelve algo. |
| 11 | Ingesta | Embeddings primero, compensación si falla Qdrant, estado final garantizado. |
| 12 | `/search` | Solo recuperación: barata, auditable y sin modelo generativo. |
| 13 | `/ask` | Recuperación + prompt + Gemini; devuelve respuesta y fuentes. |
| 14 | Esquemas | El contrato público: validación, filtrado de salida y Swagger. |
| 15 | Borrado | Orden pensado para que cada fallo deje un estado recuperable. |
| 16 | Depuración | `/search` separa los fallos de recuperación de los de generación. |
| 17 | Prompt | Reglas claras y fuentes etiquetadas; mejorable en inyección, idioma y citas. |
