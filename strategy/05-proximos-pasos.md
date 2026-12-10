# 🛠️ Próximos pasos: tareas concretas

[← Volver a la estrategia](../strategy.md)

Las mejoras más útiles son **pequeñas y concretas**: mantienen la estructura del MVP y lo acercan a un producto real. Cada una se describe como una tarea lista para ejecutar:

- 📍 **Estado actual:** qué hay hoy en el código.
- 🛠️ **Cambios:** qué archivos se tocan y cómo.
- 🧪 **Tests:** cómo se verifica.
- ✅ **Terminado cuando:** criterio de aceptación.

## Orden recomendado

| Orden | Tarea | Esfuerzo | Desbloquea |
| :---: | :--- | :---: | :--- |
| 1 | [Interfaz de proveedores (Ollama + Gemini)](#6-interfaz-de-proveedores-ollama--gemini) | M | Oferta local/on-premise; comparar coste y calidad. |
| 2 | [Factoría de la aplicación](#1-factoría-de-la-aplicación-create_app) | S | Tests y despliegues con configuración explícita. |
| 3 | [Tests de integración condicionales](#2-tests-de-integración-condicionales) | S | Confianza con Qdrant real y Gemini real. |
| 4 | [Soporte PDF](#3-soporte-pdf-con-un-cargador-aislado) | M | Pilotos con documentos reales. |
| 5 | [Filtros por metadatos en `/search`](#4-filtros-por-metadatos-en-search) | M | Permisos; búsquedas por ámbito. |
| 6 | [Endpoint de reindexado](#5-endpoint-de-reindexado) | M | Cambiar de modelo o troceado sin perder datos. |
| 7 | [Citas por párrafo o página](#7-citas-por-párrafo-o-página) | M | Verificación de respuestas en PDF/DOCX. |
| 8 | [Interfaz sencilla](#8-interfaz-sencilla) | M | Usuarios no técnicos. |

La interfaz de proveedores sube al primer puesto porque, desde la migración a Gemini, es lo que separa el producto de los clientes con datos sensibles (ver la [estrategia](../strategy.md#2-️-la-migración-a-gemini-creó-una-tensión-que-hay-que-resolver)).

---

## 1. Factoría de la aplicación (`create_app`)

- 📍 **Estado actual:** la app es un objeto global en `app/main.py`. El objetivo original de esta tarea ("que los tests de API no necesiten arrancar Qdrant") **ya está cubierto en parte**: `tests/test_api.py` usa `httpx.ASGITransport` (que no ejecuta el arranque) y sustituye dependencias con `app.dependency_overrides`, usando Qdrant en memoria y un Gemini falso. Pero los tests **modifican un objeto global** y deben limpiar las sustituciones a mano.
- 🛠️ **Cambios:**
  1. En `app/main.py`, crear `def create_app(settings: Settings | None = None) -> FastAPI` que construya la app, registre rutas y manejadores, y reciba la configuración.
  2. Mantener `app = create_app()` al final del módulo para que `uvicorn app.main:app` siga funcionando.
  3. Hacer que los singletons de `dependencies.py` lean la configuración de la app (`app.state.settings`) en lugar de llamar a `get_settings()` directamente.
- 🧪 **Tests:** cada test crea su propia app con su configuración; desaparece la limpieza manual de `dependency_overrides`.
- ✅ **Terminado cuando:** los 68 tests pasan usando `create_app()` y no queda estado global compartido entre tests.

## 2. Tests de integración condicionales

- 📍 **Estado actual:** todos los tests son offline (Qdrant en memoria, Gemini falso). Las pruebas contra Gemini y Qdrant reales se hicieron a mano (ver `results.md`).
- 🛠️ **Cambios:**
  1. Crear `tests/integration/` con un marcador `@pytest.mark.integration`.
  2. Saltar los tests automáticamente si el servicio no está disponible: Qdrant si no responde en `QDRANT_HOST:QDRANT_PORT`; Gemini si no hay `GEMINI_API_KEY`.
  3. Configurar `pytest` para que `uv run pytest` **excluya** los de integración por defecto y `uv run pytest -m integration` los ejecute.
  4. Automatizar el flujo de `results.md`: subir los documentos de ejemplo, buscar, preguntar y borrar.
- 🧪 **Tests:** son los propios tests de integración, que usan una colección temporal y la borran al terminar.
- ✅ **Terminado cuando:** `uv run pytest` sigue siendo offline y rápido, y `uv run pytest -m integration` reproduce las pruebas de `results.md` automáticamente.

## 3. Soporte PDF con un cargador aislado

- 📍 **Estado actual:** `DocumentLoader` solo acepta `.txt` y `.md`, y la ruta usa `DocumentLoader.supported_extensions` para validar.
- 🛠️ **Cambios:**
  1. Crear `app/services/loaders/` con una interfaz común (`load(path) -> list[TextBlock]`, donde `TextBlock` lleva `text` y `page`).
  2. Mover el cargador actual a `text_loader.py` y añadir `pdf_loader.py` con una librería de extracción de texto PDF.
  3. Un registro por extensión; `supported_extensions` se deriva del registro (una sola fuente de verdad).
  4. Detectar PDFs sin texto (escaneados) y devolver un `400` claro en lugar de un documento vacío.
  5. Añadir un límite de tamaño de subida (`MAX_UPLOAD_MB`).
- 🧪 **Tests:** PDFs pequeños de prueba en `tests/fixtures/` (con texto, vacío y escaneado); un test de API que sube un PDF y lo encuentra con `/search`.
- ✅ **Terminado cuando:** un PDF con texto se indexa y es buscable, y los errores de PDF dan mensajes claros.

## 4. Filtros por metadatos en `/search`

- 📍 **Estado actual:** `SearchRequest` solo tiene `query` y `top_k`; el payload de Qdrant tiene `document_id`, `chunk_id`, `filename`, `chunk_index` y `text`.
- 🛠️ **Cambios:**
  1. Añadir metadatos opcionales a la subida (`doc_type`, `department`, `language`) como campos de formulario, guardados en SQLite y en el payload.
  2. Añadir a `SearchRequest` y `AskRequest` un objeto `filters` opcional (por ejemplo, `{"department": "legal", "doc_type": "policy"}`).
  3. En `VectorStore.search`, traducir los filtros a un `models.Filter` de Qdrant (`query_filter`).
  4. Crear **índices de payload** para los campos filtrables en `ensure_collection`.
  5. Requiere migraciones de base de datos (introducir Alembic con este cambio).
- 🧪 **Tests:** dos documentos de departamentos distintos; la búsqueda filtrada solo devuelve el del departamento pedido.
- ✅ **Terminado cuando:** `/search` y `/ask` aceptan filtros, y un fragmento fuera del filtro **nunca** llega al prompt.

## 5. Endpoint de reindexado

- 📍 **Estado actual:** cambiar el modelo de embeddings o el troceado obliga a borrar la colección y subir todo otra vez a mano. La app solo detecta cambios de **tamaño** del vector.
- 🛠️ **Cambios:**
  1. Registrar la versión del índice (modelo, dimensiones, versión del troceador) en SQLite.
  2. `POST /admin/reindex` crea una colección nueva (`documents_vN`) y reprocesa todos los documentos desde los archivos guardados en disco (que ya se conservan).
  3. Al terminar, cambia un **alias** de Qdrant para que las búsquedas usen la nueva colección. La anterior se conserva hasta confirmar que todo va bien.
  4. Ejecutarlo en segundo plano y exponer el progreso (`GET /admin/reindex/{job_id}`).
- 🧪 **Tests:** indexar con un troceador, reindexar con otro y comprobar que cambia el número de fragmentos sin perder documentos.
- ✅ **Terminado cuando:** se puede cambiar de modelo o de troceado sin tiempo sin servicio y con vuelta atrás.

## 6. Interfaz de proveedores (Ollama + Gemini)

- 📍 **Estado actual:** `LLMService` y `EmbeddingService` llaman directamente al SDK de Gemini (`client.aio.models.*`). Cambiar de proveedor obliga a reescribirlos.
- 🛠️ **Cambios:**
  1. Definir dos interfaces con `typing.Protocol` en `app/services/providers/base.py`:

     ```python
     class GenerationProvider(Protocol):
         async def generate(self, prompt: str) -> str: ...

     class EmbeddingProvider(Protocol):
         dimensions: int
         async def embed_documents(self, texts: list[str], title: str | None = None) -> list[list[float]]: ...
         async def embed_query(self, text: str) -> list[float]: ...
     ```

  2. Implementaciones: `GeminiGeneration` y `GeminiEmbeddings` (el código actual, movido), y `OllamaGeneration` y `LocalEmbeddings` (sentence-transformers).
  3. Configuración: `LLM_PROVIDER=gemini|ollama` y `EMBEDDING_PROVIDER=gemini|local`. `dependencies.py` elige la implementación.
  4. Errores comunes: cada proveedor traduce sus fallos a la misma jerarquía (`ProviderUnavailableError`, `ProviderTimeoutError`, `ProviderRequestError`), generalizando la actual `GeminiError`.
  5. Cada proveedor de embeddings necesita **su propia colección** (dimensiones y semántica distintas), conectado con el versionado del índice (tarea 5).
- 🧪 **Tests:** los mismos tests de `RAGService` y `RetrievalService` se ejecutan con un proveedor falso. Tests de contrato que cualquier proveedor debe pasar.
- ✅ **Terminado cuando:** se cambia de Gemini a local (y al revés) solo con variables de entorno, sin tocar la recuperación.

> 💡 **Por qué es la tarea más valiosa:** permite comparar generación local y alojada **sin reescribir la recuperación**. La forma de recuperar fragmentos no cambia; solo cambia quién redacta la respuesta, según el **coste**, la **privacidad**, la **latencia** o la **calidad** que necesite cada cliente.

## 7. Citas por párrafo o página

- 📍 **Estado actual:** las fuentes indican `filename` y `chunk_index`; el prompt etiqueta cada fragmento como `Source: archivo chunk N`.
- 🛠️ **Cambios:**
  1. Los cargadores (tarea 3) devuelven la ubicación de cada bloque; el troceador la conserva en cada fragmento.
  2. Añadir `page` y `section` al modelo `DocumentChunk`, al payload de Qdrant y a `SearchResultRead`.
  3. Etiquetar las fuentes del prompt con la ubicación (`Source: contrato.pdf, page 12`).
  4. Opcional: salida estructurada del modelo (respuesta + ids de fragmentos citados) para devolver solo las fuentes realmente usadas.
- 🧪 **Tests:** un PDF de varias páginas; la fuente devuelta indica la página correcta.
- ✅ **Terminado cuando:** cada fuente de un PDF o DOCX indica página o sección.

## 8. Interfaz sencilla

- 📍 **Estado actual:** solo Swagger UI y `curl`.
- 🛠️ **Cambios:**
  1. **Después** de estabilizar el backend (tareas 1–7), una interfaz mínima: subir documentos y ver su estado, buscar, preguntar y ver las fuentes.
  2. Las fuentes son **clicables** y muestran el fragmento (y la página, cuando exista).
  3. La interfaz no tiene lógica propia: consume la API existente. Se puede servir como archivos estáticos desde FastAPI o desplegar aparte.
- 🧪 **Tests:** pruebas de extremo a extremo del flujo principal (subir → preguntar → abrir fuente).
- ✅ **Terminado cuando:** un usuario no técnico puede completar el flujo sin ayuda.

---

## 📋 Antes de dar cualquier tarea por terminada

- [ ] `uv run pytest` pasa (offline).
- [ ] `uv run ruff check app tests` y `uv run mypy app` sin errores.
- [ ] `README.md`, `.env.example` y `CLAUDE.md` actualizados si cambian endpoints, configuración o comportamiento.
- [ ] Si afecta a la recuperación o a la generación: métricas del conjunto de evaluación comparadas con la versión anterior.
