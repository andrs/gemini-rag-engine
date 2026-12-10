# 🔮 Implementaciones futuras: del MVP a un sistema de producción

[← Volver a la estrategia](../strategy.md)

Este documento describe las capacidades que necesita un sistema de búsqueda semántica en producción y **cómo encajan en la arquitectura actual**: qué clase cambia, qué datos nuevos hacen falta y cómo se sabe que funciona.

## Visión general

```text
                       HOY (MVP)                          PRODUCCIÓN
 Extracción     .txt / .md                         PDF, DOCX, HTML, email, OCR
 Ingesta        dentro de la petición              en segundo plano, con reintentos y estados
 Troceado       ventanas de palabras               por estructura (títulos, secciones, páginas)
 Recuperación   solo vectores                      híbrida (BM25 + vectores) + reranker
 Filtros        ninguno                            fuente, tipo, fecha, proyecto, permisos
 Citas          archivo + nº de fragmento          página, sección y párrafo
 Seguridad      ninguna                            autenticación, permisos, auditoría, cifrado
 Versionado     solo control de tamaño             versión de modelo e índice, reindexado
 Operación      logs por consola                   métricas, trazas, costes, evaluación continua
```

Las cinco implementaciones prioritarias están **numeradas por orden** (1–5). Las capas base y las transversales (seguridad y operación) se describen al principio y al final.

---

## 0. Capas base: extracción, ingesta y metadatos

### Extracción de más formatos

- **Formatos:** PDF, DOCX, HTML, correo electrónico y, si hace falta, OCR para documentos escaneados.
- **Diseño:** un cargador por formato detrás de una interfaz común. Cada uno devuelve **bloques con ubicación** (texto + página + sección), no una sola cadena.
- **Dónde:** `app/services/document_loader.py` pasa a ser un paquete `app/services/loaders/` con un registro por extensión.
- **Conectores:** en una fase posterior, sincronizar fuentes externas (SharePoint, Google Drive, Confluence…) en lugar de subir archivos a mano. Cada conector solo produce archivos para el mismo pipeline.

### Ingesta asíncrona

- **Diseño:** `POST /documents/upload` responde `202` y encola el trabajo; un worker ejecuta `IngestionService.index_document`.
- **Estados:** `queued → processing → indexed | failed`, con `error_message` y número de intentos.
- **Reintentos:** automáticos para errores transitorios (429, 503, timeouts); inmediatos a `failed` para errores del contenido (archivo vacío, formato no válido).

### Troceado por estructura

- **Problema actual:** `WordChunker` corta cada 100 palabras sin respetar frases ni secciones, y pierde el formato.
- **Diseño:** trocear por secciones (títulos de Markdown, encabezados de PDF/DOCX) y, dentro de cada sección, por párrafos hasta un tamaño máximo en **tokens**. Añadir el título de la sección al texto que se envía al modelo de embeddings (ya se hace con el nombre de archivo en el prefijo `title:`).
- **Requisito:** cambiar el troceador obliga a **reindexar** (ver §3).

---

## 1. Búsqueda híbrida

### Problema

La búsqueda vectorial entiende significados, pero puede fallar con **términos exactos**: códigos de producto, identificadores de factura, CVE, nombres de funciones, números de cláusula. En esos casos el usuario espera precisión total.

### Diseño

Combinar dos recuperadores y fusionar sus resultados:

```text
                     ┌─► vector denso (semántico) ──► candidatos A ─┐
 consulta ──► Qdrant ┤                                              ├─► fusión RRF ─► top_k
                     └─► vector disperso (léxico) ──► candidatos B ─┘
```

1. **Vectores dispersos en Qdrant:** cada punto guarda dos vectores con nombre, uno denso (`dense`, el actual) y uno disperso (`sparse`, tipo BM25 o SPLADE). Qdrant admite vectores dispersos desde hace varias versiones.
2. **Consulta con la Query API:** `query_points` con dos `prefetch` (uno por vector) y una fusión **Reciprocal Rank Fusion** (RRF). La Query API (Qdrant ≥ 1.10) ya está disponible en la versión 1.12 que usa el proyecto.
3. **Alternativa sin Qdrant:** el índice de texto completo de la base de datos (FTS5 en SQLite o `tsvector` en PostgreSQL) y la fusión en Python.

### Cambios en el código

| Archivo | Cambio |
| :--- | :--- |
| `app/services/vector_store.py` | Colección con vectores con nombre (`dense`, `sparse`); `search` con `prefetch` + fusión. |
| `app/services/embedding_service.py` | Nuevo método para el vector disperso (o un servicio aparte). |
| `app/services/retrieval_service.py` | Sin cambios de interfaz: `search(query, top_k)` sigue igual para `/search` y `/ask`. |

### Cómo saber que funciona

Añadir al conjunto de evaluación (§5) preguntas con identificadores exactos. La búsqueda híbrida debe mejorar esas preguntas **sin empeorar** las semánticas.

---

## 2. Recuperación con metadatos

### Problema

El payload actual guarda `document_id`, `chunk_id`, `filename`, `chunk_index` y `text`. No se puede limitar una búsqueda a "solo documentos del departamento legal publicados este año".

### Diseño

Ampliar los metadatos en SQLite **y** en el payload de Qdrant:

| Campo | Ejemplo | Uso |
| :--- | :--- | :--- |
| `doc_type` | `policy`, `contract`, `postmortem` | Filtrar por tipo. |
| `department` | `legal`, `engineering` | Filtrar por área. |
| `language` | `es`, `en` | Filtrar por idioma. |
| `source_system` | `upload`, `sharepoint` | Saber de dónde viene. |
| `author` | `maria.lopez` | Auditoría. |
| `created_at`, `version` | `2026-03-01`, `v3` | Usar la versión vigente. |
| `acl_groups` | `["legal", "management"]` | **Permisos** (ver §6). |

- **Filtrar antes de generar:** los filtros se aplican en Qdrant (`query_filter`), así que el modelo **solo ve** fragmentos del ámbito correcto.
- **Índices de payload** en los campos filtrables para que la búsqueda siga siendo rápida.
- Ver la tarea concreta en [Próximos pasos §4](05-proximos-pasos.md#4-filtros-por-metadatos-en-search).

---

## 3. Versionado de modelo e índice

### Problema

Los embeddings **no son un almacenamiento neutro**: dependen del modelo que los generó **y** de la estrategia de troceado. Si cambia cualquiera de los dos, los vectores viejos y nuevos dejan de ser comparables. Hoy la aplicación solo detecta un cambio de **tamaño**, no un cambio de modelo con el mismo tamaño.

### Diseño

```text
 index_versions (SQLite)
 ┌────────┬─────────────────────┬──────┬────────────────┬──────────┐
 │ versión│ modelo              │ dims │ troceador      │ estado   │
 ├────────┼─────────────────────┼──────┼────────────────┼──────────┤
 │ v1     │ gemini-embedding-2  │ 768  │ words-100-20   │ retirada │
 │ v2     │ gemini-embedding-2  │ 768  │ sections-512t  │ activa   │◄── alias "documents"
 └────────┴─────────────────────┴──────┴────────────────┴──────────┘
          colecciones Qdrant: documents_v1, documents_v2
```

1. Cada combinación modelo + troceador es una **versión de índice** con su propia colección.
2. La aplicación consulta siempre un **alias** de Qdrant que apunta a la versión activa.
3. Para cambiar de modelo: construir la nueva versión en paralelo, **evaluarla**, cambiar el alias. La vuelta atrás es inmediata.
4. Al arrancar, comprobar que la configuración coincide con la versión activa.

---

## 4. Citas a nivel de fuente

### Problema

Hoy una respuesta cita `security_policy.md chunk 0`. En un PDF de 80 páginas, "fragmento 37" no le sirve a nadie para verificar la respuesta.

### Diseño

- Los cargadores (§0) conservan **página, título de sección y posición del párrafo** de cada bloque.
- Cada fragmento hereda esa ubicación y la guarda en el payload (`page`, `section`, `char_start`, `char_end`).
- El prompt etiqueta cada fuente con su ubicación: `Source: contrato.pdf, page 12, section "Termination"`.
- La interfaz puede abrir el documento **en la página citada** y resaltar el fragmento.
- **Citas estructuradas:** pedir al modelo una salida JSON (`answer` + ids de fragmentos citados) para que `sources` contenga solo los fragmentos realmente usados, y no todos los recuperados.

---

## 5. Evaluación

### Problema

Los tests actuales (68, offline) verifican que el **software** funciona. No verifican que las **respuestas** sean buenas. Un sistema de IA aplicada necesita las dos cosas: sin medir la calidad, no se sabe si un cambio mejora el sistema o solo produce respuestas más fluidas.

### Diseño

Un **conjunto de evaluación** versionado en el repositorio (por ejemplo, `eval/questions.yaml`):

```yaml
- question: "How soon must expense reports be submitted?"
  expected_sources: ["travel_policy.md"]
  expected_answer_contains: ["14 days"]

- question: "What is the capital of Australia?"
  expected_sources: []
  expect_refusal: true
```

| Métrica | Qué mide | Cómo |
| :--- | :--- | :--- |
| **Hit rate @k** | ¿La fuente correcta aparece en los `top_k`? | Automático, con `/search`. |
| **MRR** | ¿En qué posición aparece? | Automático. |
| **Fidelidad** | ¿Cada afirmación está respaldada por las fuentes? | Revisión humana o un LLM como juez, con muestreo humano. |
| **Negativa correcta** | ¿Dice "no lo sé" cuando no hay respuesta? | Automático (`expect_refusal`). |
| **Regresión de alucinaciones** | Preguntas que antes fallaron. | Se añaden al conjunto cada vez que se detecta un fallo. |
| **Latencia** | Ingesta, búsqueda y `/ask`. | Medición en cada ejecución. |

- La evaluación de **recuperación** es barata y se puede ejecutar en cada cambio.
- La de **generación** es más cara (llama al modelo) y se ejecuta antes de cada versión o al cambiar de modelo o de prompt.
- **Regla:** ningún cambio de troceado, `top_k`, modelo o prompt se acepta sin comparar sus métricas con las de la versión anterior.

---

## 6. Seguridad como requisito central

> 🔒 **Un RAG que ignora la autorización puede filtrar información aunque el modelo se comporte perfectamente.** El fallo no está en el modelo, sino en entregarle un fragmento que el usuario no debía ver.

| Control | Diseño |
| :--- | :--- |
| Autenticación | OAuth2/OIDC con el proveedor de identidad del cliente. |
| Autorización en la recuperación | Filtro de Qdrant por `tenant_id` y `acl_groups` en **cada** búsqueda. |
| Borrado completo | Ya existe: `DELETE` elimina metadatos, vectores y archivo. Añadir verificación y reconciliación periódica. |
| Auditoría | Registrar quién buscó qué y qué fragmentos recibió. |
| Cifrado | En tránsito (TLS) y en reposo (disco, copias de seguridad). |
| Retención | Políticas de borrado automático por tipo de documento. |
| Inyección de instrucciones | Reglas en `system_instruction`, contexto delimitado y tratado como datos (ver `funcionalidad.md` §17). |
| Proveedor del modelo | Opción local para datos sensibles; revisión de las condiciones de uso de datos del proveedor externo. |

---

## 7. Operación y observabilidad

Los sistemas de IA aplicada necesitan la monitorización **tradicional** más una evaluación **específica del modelo**:

| Tipo | Señales |
| :--- | :--- |
| Software | Tasa de éxito de ingesta, tasa de error de `/ask` y `/search`, latencia por endpoint, disponibilidad de Qdrant. |
| Componentes de IA | Latencia de embeddings, latencia de búsqueda en Qdrant, latencia de generación, tokens usados, coste. |
| Calidad | Hit rate y fidelidad del conjunto de evaluación; % de respuestas "no lo sé"; valoraciones de los usuarios. |

---

## 🧭 Orden y dependencias

```text
 0. Capas base (formatos, ingesta asíncrona, metadatos)
        │
        ├──► 1. Búsqueda híbrida ─────────┐
        ├──► 2. Recuperación con metadatos ┼──► 6. Seguridad (permisos = filtros de metadatos)
        ├──► 3. Versionado + reindexado ───┘
        └──► 4. Citas a nivel de fuente (necesita cargadores con ubicación)

 5. Evaluación ─── transversal: se construye primero y valida todo lo demás
 7. Operación ──── transversal: crece con cada fase
```

> 💡 **La evaluación va primero aunque tenga el número 5.** Es la herramienta que demuestra si las implementaciones 1–4 mejoran algo de verdad.
