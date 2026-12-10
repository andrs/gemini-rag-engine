# 🧭 Estrategia: de MVP a producto

Este documento convierte las secciones de límites, monetización, público objetivo, implementaciones futuras, próximos pasos y consideración final en una **estrategia ejecutable** para `semantic-search-mvp`.

Cada sección se desarrolla en su propio archivo dentro de [`strategy/`](strategy/). Este documento resume las decisiones clave, une las seis partes en una **hoja de ruta única** y explica en qué orden conviene abordarlas.

## 📚 Documentos

| # | Documento | Pregunta que responde |
| :--- | :--- | :--- |
| 1 | [🚧 Límites](strategy/01-limitaciones.md) | ¿Qué le falta al MVP, qué riesgo supone cada carencia y cuándo hay que resolverla? |
| 2 | [💰 Monetización](strategy/02-monetizacion.md) | ¿Cómo se gana dinero con esto y en qué orden se activan las vías de ingreso? |
| 3 | [🎯 Público objetivo](strategy/03-publico-objetivo.md) | ¿A quién se vende primero y cómo se reconoce un buen cliente? |
| 4 | [🔮 Implementaciones futuras](strategy/04-implementaciones-futuras.md) | ¿Qué capacidades técnicas necesita el producto y cómo encajan en la arquitectura actual? |
| 5 | [🛠️ Próximos pasos](strategy/05-proximos-pasos.md) | ¿Cuáles son las primeras tareas concretas, con archivos, tests y criterio de terminado? |
| 6 | [🧱 Consideración final](strategy/06-consideracion-final.md) | ¿Qué principios deben guiar cada decisión futura? |

---

## 🔑 Las cinco decisiones que ordenan todo lo demás

### 1. El producto no vende el modelo: vende acceso fiable a conocimiento interno

El valor está en **recuperar la evidencia correcta** y mostrar de dónde sale cada respuesta. Por eso las inversiones prioritarias son de **recuperación** (búsqueda híbrida, filtros, reranking) y de **control** (permisos, versionado), no de "un modelo más grande".

### 2. ⚠️ La migración a Gemini creó una tensión que hay que resolver

La versión actual envía **todo** a Gemini: los embeddings de cada documento, cada consulta y cada pregunta. Esto choca con la propuesta de valor más fuerte para los clientes sensibles (legal, salud, industria), que es que **los documentos no salgan de su infraestructura**.

La decisión estratégica es introducir una **frontera de proveedores** (interfaces para embeddings y para generación) que permita elegir por cliente:

| Perfil del cliente | Embeddings | Generación |
| :--- | :--- | :--- |
| Datos poco sensibles, quiere calidad sin mantener infraestructura | Gemini | Gemini |
| Datos sensibles, acepta un proveedor externo solo para redactar | Local | Gemini (con revisión contractual) |
| Datos confidenciales o regulados | Local | Local (Ollama u otro) |

Sin esta frontera, el producto solo puede venderse a clientes que aceptan enviar sus documentos a un tercero. Es la **primera pieza técnica** de la hoja de ruta.

### 3. Primero ingresos por servicios, después producto

El orden recomendado de monetización es:

```text
 Consultoría de implantación ──► Paquete vertical ──► Paquete on-premise ──► Suscripción gestionada
   (ingresos inmediatos,          (oferta repetible,     (clientes regulados)     (ingresos recurrentes,
    aprendizaje real)              venta más corta)                                exige operaciones maduras)
```

Cada etapa financia y valida la siguiente. La suscripción gestionada va al final porque exige justo lo que el MVP no tiene: multiusuario, observabilidad, versionado y operaciones 24/7.

### 4. Empezar por un vertical y por pymes

El primer mercado son **pymes y departamentos** con muchos documentos y poca capacidad de ingeniería, en **un vertical concreto** (por ejemplo, políticas internas y cumplimiento). Un vertical hace medible el valor ("¿cuánto tarda hoy tu equipo en encontrar la política correcta?") y acorta la venta.

### 5. La arquitectura explícita es una ventaja, no un detalle

Ingesta, almacén vectorial, recuperación y proveedor de LLM son los **puntos de control** de calidad, coste, privacidad y fiabilidad. Toda mejora futura debe reforzar esas fronteras, no difuminarlas (ver [Consideración final](strategy/06-consideracion-final.md)).

---

## 🗺️ Hoja de ruta unificada

Las fases se ordenan por **dependencias**, no por fechas. Cada fase deja el sistema en un estado utilizable.

### Fase 0: Cimientos técnicos

> 🎯 **Objetivo:** que el código pueda crecer sin romperse y que los cambios de proveedor sean posibles.

| Trabajo | Por qué ahora | Detalle |
| :--- | :--- | :--- |
| Frontera de proveedores (embeddings + generación) | Desbloquea la oferta local/on-premise y comparar coste y calidad. | [Próximos pasos §6](strategy/05-proximos-pasos.md#6-interfaz-de-proveedores-ollama--gemini) |
| Factoría de la app (`create_app`) | Tests y despliegues con configuración explícita. | [Próximos pasos §1](strategy/05-proximos-pasos.md#1-factoría-de-la-aplicación-create_app) |
| Tests de integración opcionales | Validar Qdrant real y Gemini real sin romper los tests offline. | [Próximos pasos §2](strategy/05-proximos-pasos.md#2-tests-de-integración-condicionales) |
| Conjunto de evaluación mínimo (20–30 preguntas) | Sin medir, ninguna mejora de calidad se puede demostrar. | [Implementaciones futuras §5](strategy/04-implementaciones-futuras.md#5-evaluación) |

### Fase 1: Producto piloto vendible (consultoría y vertical)

> 🎯 **Objetivo:** poder instalarlo para un primer cliente real con sus documentos.

| Trabajo | Por qué ahora | Detalle |
| :--- | :--- | :--- |
| Soporte PDF (y después DOCX) con páginas | Los clientes reales no tienen solo Markdown. | [Próximos pasos §3](strategy/05-proximos-pasos.md#3-soporte-pdf-con-un-cargador-aislado) |
| Metadatos + filtros en `/search` | Restringir por departamento, tipo o fecha. Base de los permisos. | [Próximos pasos §4](strategy/05-proximos-pasos.md#4-filtros-por-metadatos-en-search) |
| Búsqueda híbrida (BM25 + vectores) | Los clientes buscan códigos, cláusulas e identificadores exactos. | [Implementaciones futuras §1](strategy/04-implementaciones-futuras.md#1-búsqueda-híbrida) |
| Versionado de modelo e índice + reindexado | Cambiar de modelo sin corromper el índice. | [Próximos pasos §5](strategy/05-proximos-pasos.md#5-endpoint-de-reindexado) |
| Límite de tamaño de subida | Evitar que un archivo enorme tumbe el servicio. | [Límites §2](strategy/01-limitaciones.md#2--indexado-dentro-de-la-petición-de-subida) |

### Fase 2: Multiusuario y on-premise

> 🎯 **Objetivo:** vender a organizaciones con varios equipos y datos sensibles.

| Trabajo | Por qué ahora | Detalle |
| :--- | :--- | :--- |
| Autenticación + permisos por documento | Sin esto, el RAG filtra información entre usuarios. | [Límites §4](strategy/01-limitaciones.md#4--sin-autenticación-autorización-ni-aislamiento-por-usuario) |
| Ingesta en segundo plano con reintentos | Corpus grandes, cargas masivas iniciales. | [Límites §2](strategy/01-limitaciones.md#2--indexado-dentro-de-la-petición-de-subida) |
| Citas a nivel de página/sección | Confianza y auditoría en sectores regulados. | [Implementaciones futuras §4](strategy/04-implementaciones-futuras.md#4-citas-a-nivel-de-fuente) |
| Reranker | Mejor orden de resultados una vez que hay volumen. | [Límites §6](strategy/01-limitaciones.md#6--sin-reranker) |
| Interfaz web sencilla | Usuarios no técnicos. | [Próximos pasos §8](strategy/05-proximos-pasos.md#8-interfaz-sencilla) |

### Fase 3: Servicio gestionado (SaaS)

> 🎯 **Objetivo:** ingresos recurrentes con operación propia.

| Trabajo | Por qué ahora | Detalle |
| :--- | :--- | :--- |
| Observabilidad completa (métricas, trazas, costes) | Operar a varios clientes exige saber qué pasa. | [Límites §10](strategy/01-limitaciones.md#10--observabilidad-limitada-a-logs-básicos) |
| Aislamiento por cliente (tenant) | Un cliente nunca debe ver datos de otro. | [Implementaciones futuras §6](strategy/04-implementaciones-futuras.md#6-seguridad-como-requisito-central) |
| Conectores (SharePoint, Drive, Confluence…) | Sincronizar fuentes sin subir archivos a mano. | [Implementaciones futuras §0](strategy/04-implementaciones-futuras.md#0-capas-base-extracción-ingesta-y-metadatos) |
| Consistencia reforzada + reconciliación | Corregir automáticamente los estados a medias. | [Límites §3](strategy/01-limitaciones.md#3--sqlite-y-qdrant-coordinados-por-código-no-por-una-transacción) |
| Migración a PostgreSQL + Qdrant servidor | SQLite y Qdrant embebido son de una sola máquina. | [Límites, otros](strategy/01-limitaciones.md#-otros-límites-relevantes) |

---

## 📏 Cómo sabremos que funciona

| Dimensión | Indicador | Dónde se define |
| :--- | :--- | :--- |
| Calidad de recuperación | % de preguntas con la fuente correcta en el top-k | [Implementaciones futuras §5](strategy/04-implementaciones-futuras.md#5-evaluación) |
| Fidelidad | % de respuestas sin afirmaciones no respaldadas | [Implementaciones futuras §5](strategy/04-implementaciones-futuras.md#5-evaluación) |
| Negativa correcta | % de preguntas sin respuesta en los documentos que reciben "no lo sé" | [Implementaciones futuras §5](strategy/04-implementaciones-futuras.md#5-evaluación) |
| Fiabilidad | Tasa de éxito de ingesta; tasa de error de `/ask` | [Límites §10](strategy/01-limitaciones.md#10--observabilidad-limitada-a-logs-básicos) |
| Negocio | Tiempo ahorrado por búsqueda; adopción semanal; renovación del piloto | [Monetización](strategy/02-monetizacion.md#-cómo-medir-el-valor-para-el-cliente) |
| Coste | Coste por consulta y por documento indexado | [Monetización](strategy/02-monetizacion.md#-economía-unitaria) |

---

## ⚠️ Riesgos principales

| Riesgo | Impacto | Mitigación |
| :--- | :--- | :--- |
| Dependencia de un único proveedor de IA | Precios, cambios de modelo o retirada de modelos. | Frontera de proveedores (Fase 0). |
| Fuga de información entre usuarios | Pérdida de confianza y problemas legales. | Permisos filtrados **en la recuperación**, no en la respuesta (Fase 2). |
| Respuestas convincentes pero incorrectas | El usuario deja de confiar en la herramienta. | Evaluación continua, citas precisas, regla de negativa. |
| Mezclar vectores de modelos distintos | Degradación silenciosa de la búsqueda. | Versionado de índice (Fase 1). |
| Competir con herramientas genéricas de IA | Producto sin diferenciación. | Verticalización + despliegue privado + citas verificables. |
