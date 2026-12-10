# 🚧 Límites: estrategia para cada carencia del MVP

[← Volver a la estrategia](../strategy.md)

## Punto de partida

El MVP está **incompleto a propósito**. Sus límites son **fronteras de diseño, no descuidos**: cada uno se dejó fuera para que el flujo principal (ingesta → embeddings → recuperación → respuesta) se pueda leer y explicar sin ruido.

La estrategia no es "resolverlos todos", sino decidir **cuándo** cada límite empieza a doler y resolverlo **justo antes** de ese momento. Para cada límite se indica:

- 📍 **Estado actual:** qué hace hoy el código (con referencia al archivo).
- ⚠️ **Riesgo:** qué pasa si no se resuelve.
- 🚦 **Disparador:** la señal que indica que ha llegado el momento de resolverlo.
- 🛠️ **Solución propuesta:** cómo resolverlo dentro de la arquitectura actual.
- 📐 **Esfuerzo:** S (pequeño), M (medio) o L (grande), en términos relativos.
- 🗺️ **Fase:** en qué fase de la [hoja de ruta](../strategy.md#️-hoja-de-ruta-unificada) encaja.

---

## 1. 📄 Solo archivos de texto y Markdown

- 📍 **Estado actual:** `DocumentLoader` (`app/services/document_loader.py`) acepta `.txt` y `.md` en UTF-8. El resto da `400`. El Markdown se lee como texto plano.
- ⚠️ **Riesgo:** los clientes reales guardan su conocimiento en PDF, Word, correos y wikis. Sin estos formatos, no hay piloto posible.
- 🚦 **Disparador:** el primer cliente piloto.
- 🛠️ **Solución propuesta:**
  1. Convertir `DocumentLoader` en un **registro de cargadores** por extensión: `{".pdf": PdfLoader, ".docx": DocxLoader, ...}`.
  2. Que cada cargador devuelva **bloques con ubicación** (página, sección, título), no solo una cadena. Esto prepara las citas precisas ([Implementaciones futuras §4](04-implementaciones-futuras.md#4-citas-a-nivel-de-fuente)).
  3. Mantener la validación de extensión en un solo lugar (`supported_extensions` se derivaría del registro).
  4. OCR solo bajo demanda: es lento y caro, y solo hace falta para documentos escaneados.
- 📐 **Esfuerzo:** M (PDF y DOCX), L (con OCR).
- 🗺️ **Fase:** 1.

## 2. ⏳ Indexado dentro de la petición de subida

- 📍 **Estado actual:** `POST /documents/upload` espera a que se generen todos los embeddings (`app/api/documents.py:58-63`). No hay límite de tamaño: `await file.read()` carga el archivo entero en memoria.
- ⚠️ **Riesgo:** con archivos grandes, la petición tarda mucho y el cliente puede cortarla. Una carga inicial de miles de documentos es inviable. Un archivo enorme puede agotar la memoria.
- 🚦 **Disparador:** documentos de más de unas decenas de páginas, o una carga masiva inicial.
- 🛠️ **Solución propuesta:**
  1. **Inmediato (S):** límite de tamaño configurable (`MAX_UPLOAD_MB`) y escritura por bloques.
  2. **Después (M):** responder `202 Accepted` con el `document_id` y estado `queued`; un **worker** procesa la cola. El cliente consulta `GET /documents/{id}` hasta ver `indexed` o `failed`.
  3. Añadir estados intermedios al `DocumentStatus` (`queued`, `processing`) y un campo `error_message` para explicar los fallos.
  4. Reintentos automáticos con espera exponencial para errores transitorios (429, 503 de Gemini).
  5. Para empezar, el worker puede ser una tarea asíncrona en el mismo proceso. Una cola externa solo cuando haya varios procesos.
- 📐 **Esfuerzo:** S (límite) + M (worker).
- 🗺️ **Fase:** límite en la 1; worker en la 2.

## 3. 🧩 SQLite y Qdrant coordinados por código, no por una transacción

- 📍 **Estado actual:** la consistencia depende del orden de los pasos y de una compensación (`app/services/ingestion_service.py:61-71`). Si el proceso muere entre la escritura en SQLite y la de Qdrant, queda un documento a medias en estado `uploaded`.
- ⚠️ **Riesgo:** fragmentos sin vector, vectores sin fila o documentos "atascados". Con volumen, estos casos raros se vuelven frecuentes.
- 🚦 **Disparador:** ingesta en segundo plano (más pasos, más posibilidades de interrupción) o más de un proceso.
- 🛠️ **Solución propuesta:**
  1. **Trabajos idempotentes:** que reindexar un documento sea siempre seguro (`upsert` por id ya lo es en Qdrant; en SQLite, borrar y recrear los fragmentos del documento).
  2. **Patrón outbox:** registrar en SQLite la intención ("indexar documento X") en la misma transacción que el documento. Un worker la ejecuta y la marca como hecha.
  3. **Reconciliación periódica:** comparar los ids de `document_chunks` con los ids de los puntos de Qdrant (son los mismos por diseño) y los archivos de `uploaded_docs/` con la columna `file_path`. Corregir o alertar.
  4. **Recuperar documentos atascados:** al arrancar, reencolar los que lleven demasiado tiempo en `uploaded`/`processing`.
- 📐 **Esfuerzo:** M.
- 🗺️ **Fase:** 3 (reconciliación); idempotencia junto con el worker en la 2.

## 4. 🔓 Sin autenticación, autorización ni aislamiento por usuario

- 📍 **Estado actual:** cualquiera que llegue a la API puede subir, leer, buscar y borrar **todo**. Todos los documentos están en una sola colección de Qdrant.
- ⚠️ **Riesgo:** es el **riesgo más grave** en cuanto hay más de un usuario. Un RAG sin permisos **filtra información** aunque el modelo se comporte bien: basta con que recupere un fragmento que el usuario no debería ver.
- 🚦 **Disparador:** el primer despliegue con más de un usuario o fuera de `localhost`.
- 🛠️ **Solución propuesta:**
  1. **Autenticación:** OAuth2/OIDC con el proveedor de identidad del cliente (Azure AD, Google Workspace…) o API keys para integraciones.
  2. **Propiedad:** añadir `tenant_id` y etiquetas de acceso (`acl_groups`) al documento en SQLite **y** al payload de Qdrant.
  3. **Filtrar en la recuperación:** toda búsqueda incluye un filtro de Qdrant con los grupos del usuario. **Nunca** filtrar después de generar la respuesta: para entonces el modelo ya ha leído el fragmento prohibido.
  4. **Índices de payload** en `tenant_id` y `acl_groups` para que el filtro sea rápido.
  5. **Auditoría:** registrar quién buscó qué y qué fragmentos se le devolvieron.
- 📐 **Esfuerzo:** L.
- 🗺️ **Fase:** 2 (obligatorio antes de cualquier uso multiusuario).

## 5. 🔤 Sin búsqueda híbrida léxica + semántica

- 📍 **Estado actual:** solo búsqueda vectorial (`VectorStore.search`).
- ⚠️ **Riesgo:** falla con términos exactos: códigos de producto, números de factura, identificadores de vulnerabilidades (CVE), nombres de funciones, números de cláusula. Son justo las búsquedas en las que el usuario espera precisión total.
- 🚦 **Disparador:** el primer corpus con identificadores (es decir, casi cualquier cliente real).
- 🛠️ **Solución propuesta:** ver [Implementaciones futuras §1](04-implementaciones-futuras.md#1-búsqueda-híbrida). En resumen: vectores dispersos (BM25/SPLADE) junto a los densos en Qdrant y fusión de resultados con la Query API (`prefetch` + RRF), disponible en la versión 1.12 que ya usa el proyecto.
- 📐 **Esfuerzo:** M.
- 🗺️ **Fase:** 1.

## 6. 🏅 Sin reranker

- 📍 **Estado actual:** el orden depende solo de la similitud coseno. No hay umbral mínimo: Qdrant siempre devuelve los `top_k` más cercanos, aunque no sean relevantes.
- ⚠️ **Riesgo:** el fragmento correcto puede quedar en la posición 7 cuando el prompt solo incluye 5. Los fragmentos irrelevantes añaden ruido y coste a `/ask`.
- 🚦 **Disparador:** la evaluación muestra que la fuente correcta aparece en el top-20 pero no en el top-5.
- 🛠️ **Solución propuesta:**
  1. Recuperar más candidatos (por ejemplo, 30) y **reordenarlos** con un modelo que lea pregunta y fragmento **juntos** (cross-encoder local o una llamada de puntuación al LLM).
  2. Pasar al prompt solo los mejores 3–5.
  3. Añadir un **umbral de score calibrado** con el conjunto de evaluación para descartar coincidencias débiles.
  4. Implementarlo como un paso opcional en `RetrievalService`, de forma que `/search` y `/ask` se beneficien igual.
- 📐 **Esfuerzo:** M.
- 🗺️ **Fase:** 2.

## 7. 🏷️ Sin versionado del modelo de embeddings

- 📍 **Estado actual:** los vectores no registran qué modelo los generó. La app se niega a arrancar si cambia el **tamaño** del vector (`VectorStore.ensure_collection`), pero no si cambia el **modelo** con el mismo tamaño.
- ⚠️ **Riesgo:** si se cambia a otro modelo de 768 dimensiones, vectores viejos y nuevos se **mezclan en silencio**. Las búsquedas empeoran sin ningún error visible.
- 🚦 **Disparador:** antes del primer cambio de modelo o de estrategia de troceado.
- 🛠️ **Solución propuesta:**
  1. Guardar en SQLite una tabla `index_versions` con modelo, dimensiones, versión del troceador y fecha.
  2. Nombrar las colecciones con la versión (`documents_v2`) y consultar a través de un **alias** de Qdrant (`documents`).
  3. Comprobar al arrancar que la configuración coincide con la versión activa del índice.
  4. Guardar `embedding_model` y `chunker_version` en el payload de cada punto para auditoría.
- 📐 **Esfuerzo:** S–M.
- 🗺️ **Fase:** 1.

## 8. 🔄 Sin flujo de reindexado al cambiar de modelo

- 📍 **Estado actual:** cambiar `EMBEDDING_MODEL` o `EMBEDDING_VECTOR_SIZE` obliga a borrar la colección y volver a subir todo a mano.
- ⚠️ **Riesgo:** cambiar de modelo (por precio, calidad o retirada del modelo por el proveedor) se convierte en una migración manual con tiempo sin servicio.
- 🚦 **Disparador:** el mismo que el punto 7; ambos se resuelven juntos.
- 🛠️ **Solución propuesta:** construir la nueva versión del índice **en paralelo** a partir de los archivos guardados, validarla con el conjunto de evaluación y cambiar el alias cuando esté lista. Sin tiempo sin servicio y con vuelta atrás inmediata. Ver [Próximos pasos §5](05-proximos-pasos.md#5-endpoint-de-reindexado).
- 📐 **Esfuerzo:** M.
- 🗺️ **Fase:** 1.

## 9. 🙈 Sin interfaz de usuario

- 📍 **Estado actual:** se usa Swagger UI (`/docs`) o `curl`.
- ⚠️ **Riesgo:** los usuarios no técnicos (RR. HH., legal, soporte) no adoptarán la herramienta.
- 🚦 **Disparador:** el piloto incluye usuarios finales no técnicos.
- 🛠️ **Solución propuesta:** una interfaz mínima **después** de que el backend sea estable: subida, búsqueda, preguntas y **fuentes clicables** que muestren el fragmento citado. La UI consume la API existente sin lógica propia. Ver [Próximos pasos §8](05-proximos-pasos.md#8-interfaz-sencilla).
- 📐 **Esfuerzo:** M.
- 🗺️ **Fase:** 2.

## 10. 📉 Observabilidad limitada a logs básicos

- 📍 **Estado actual:** logs por consola. Se registran los errores de Gemini (`app/api/errors.py`) y los fallos inesperados de ingesta. No hay métricas, trazas ni seguimiento de coste.
- ⚠️ **Riesgo:** sin señales, no se puede saber si el sistema mejora o simplemente produce respuestas fluidas. Tampoco se puede facturar por uso ni detectar un aumento de costes.
- 🚦 **Disparador:** el primer cliente en producción, y obligatoriamente antes de un servicio gestionado.
- 🛠️ **Solución propuesta:**
  1. **Logs estructurados** (JSON) con un `request_id` por petición.
  2. **Métricas técnicas:** latencia de embeddings, de Qdrant y de generación; tasa de error por endpoint; tasa de éxito de ingesta.
  3. **Métricas de IA:** tokens por petición, coste estimado, % de respuestas "no lo sé", scores de recuperación.
  4. **Trazas** (OpenTelemetry) que sigan una pregunta a través de embedding → Qdrant → generación.
  5. **Evaluación continua** con el conjunto de referencia ([Implementaciones futuras §5](04-implementaciones-futuras.md#5-evaluación)).
  6. No registrar nunca prompts completos ni claves; si hacen falta para depurar, con anonimización y retención limitada.
- 📐 **Esfuerzo:** M.
- 🗺️ **Fase:** logs y métricas básicas en la 2; completo en la 3.

---

## 🧱 Otros límites relevantes

| Límite | Riesgo | Solución | Fase |
| :--- | :--- | :--- | :--- |
| 🗃️ Sin migraciones de base de datos | Cada cambio de esquema rompe instalaciones existentes. | Alembic desde el primer cambio de esquema. | 1 |
| 💾 Una sola máquina (SQLite + Qdrant embebido) | No escala ni admite varios procesos. | PostgreSQL + Qdrant en modo servidor. | 3 |
| 🌐 Los documentos salen hacia Gemini | Bloquea a los clientes con datos sensibles. | Frontera de proveedores con opción local. | 0 |

---

## 🧮 Matriz de prioridad

Cada límite se valora por su **impacto** en un cliente real y por su **esfuerzo**:

```text
 Impacto
   alto │  🔓 Permisos (L)          🔤 Híbrida (M)        📄 Formatos (M)
        │  🌐 Proveedor local (M)   🏷️🔄 Versionado+reindex (M)
        │
  medio │  ⏳ Worker (M)            🏅 Reranker (M)       📉 Observabilidad (M)
        │  🧩 Consistencia (M)
        │
   bajo │  🙈 UI (M)                🗃️ Migraciones (S)
        └──────────────────────────────────────────────────────────── Esfuerzo
```

### Dependencias entre límites

```text
 Formatos (1) ───────────────► Citas precisas
 Metadatos/filtros ──────────► Permisos (4) ──► Multiusuario / SaaS
 Versionado (7) ─────────────► Reindexado (8)
 Worker (2) ─────────────────► Consistencia reforzada (3)
 Evaluación ─────────────────► Reranker (6), umbral de score, cualquier cambio de modelo
```

> 💡 **Regla práctica:** ningún límite se resuelve "porque sí". Se resuelve cuando aparece su **disparador** y existe una forma de **medir** que la solución funciona.
