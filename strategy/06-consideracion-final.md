# 🧱 Consideración final: los principios que guían el producto

[← Volver a la estrategia](../strategy.md)

## La tesis

El valor comercial y técnico de este MVP **no viene de sustituir la búsqueda por un chatbot**. Viene de **conectar tres cosas** de una forma que los ingenieros puedan seguir entendiendo:

```text
   📚 Conocimiento privado   +   🔎 Recuperación semántica   +   🎛️ Generación controlada
   (los documentos del cliente)  (encontrar la evidencia)        (redactar solo a partir de ella)
```

Esta distinción importa:

| Enfoque | Defensa frente a la competencia | Control sobre las fuentes |
| :--- | :--- | :--- |
| Enviar la pregunta del usuario a un modelo alojado | **Baja:** cualquiera puede hacerlo con una llamada a una API. | **Débil:** la respuesta sale del entrenamiento del modelo, sin fuente verificable. |
| Recuperar primero la evidencia interna correcta y después generar | **Alta:** depende de la ingesta, los permisos y el conocimiento del dominio. | **Fuerte:** cada respuesta se apoya en documentos concretos y muestra las fuentes. |

El segundo enfoque puede integrarse en un **flujo de trabajo real** de una empresa. El primero es una demo.

---

## Los cuatro puntos de control

A medida que el producto crezca, la arquitectura debe seguir siendo **explícita**. La ingesta, el almacén vectorial, el servicio de recuperación y la frontera con el proveedor del LLM **no son detalles de implementación**: son los puntos donde se controlan la calidad, el coste, la privacidad y la fiabilidad.

| Punto de control | Dónde está hoy | Calidad | Coste | Privacidad | Fiabilidad |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 📥 **Ingesta** | `IngestionService`, `DocumentLoader`, `WordChunker` | Un mal troceado arruina la recuperación. | Nº de fragmentos = nº de embeddings. | Qué contenido entra y qué se excluye. | Estados, compensación, reintentos. |
| 🧭 **Almacén vectorial** | `VectorStore` (Qdrant) | Distancia, índices, versión del modelo. | Memoria y almacenamiento. | Aislamiento por cliente, borrado completo. | Consistencia con SQLite. |
| 🔎 **Recuperación** | `RetrievalService` | Híbrida, reranking, filtros, umbral. | `top_k` = tamaño del prompt. | **Permisos**: el filtro se aplica aquí. | Comportamiento predecible y auditable (`/search`). |
| 🤖 **Proveedor del LLM** | `LLMService`, `EmbeddingService`, `gemini.py` | Elección del modelo, prompt. | Precio por token. | Local o externo. | Timeouts, reintentos, mapeo de errores. |

> 🎯 Si alguno de estos puntos se difumina (por ejemplo, adoptando un framework que oculta la recuperación detrás de una sola llamada), se pierde la capacidad de **controlar** y **explicar** el sistema. Y esa capacidad es lo que se vende.

---

## Principios para las decisiones futuras

1. **🔎 La recuperación es el producto.** Antes de cambiar de modelo, comprueba con `/search` si la evidencia correcta llega al prompt. Si no llega, ningún modelo lo arreglará.
2. **📎 Toda respuesta muestra sus fuentes.** Una respuesta sin fuente verificable no se distingue de una alucinación.
3. **🔒 Los permisos se aplican antes de generar.** El modelo nunca debe leer un fragmento que el usuario no puede ver.
4. **🔌 El modelo es intercambiable.** Ningún código fuera de la frontera de proveedores debe depender de un proveedor concreto.
5. **📏 Medir antes de cambiar.** Ningún cambio de troceado, `top_k`, prompt o modelo se acepta sin comparar las métricas de evaluación.
6. **🧩 Explícito antes que mágico.** Se prefiere código que un ingeniero pueda leer de principio a fin a abstracciones que oculten el flujo.
7. **🪜 Crecer por fases.** Cada fase deja un sistema utilizable; ninguna mejora se añade antes de que aparezca su necesidad.

---

## ❌ Anti-patrones que hay que evitar

| Anti-patrón | Por qué es peligroso |
| :--- | :--- |
| "Usemos un modelo más grande" como primera solución | Tapa problemas de recuperación con más coste y sin arreglar la causa. |
| Filtrar permisos **después** de generar | El modelo ya leyó el contenido prohibido y puede filtrarlo en la respuesta. |
| Mezclar vectores de modelos distintos en la misma colección | Degrada la búsqueda en silencio. |
| Ocultar el pipeline detrás de un framework opaco | Se pierden los puntos de control y la capacidad de depurar. |
| Evaluar "a ojo" con unas pocas preguntas | Las mejoras percibidas no se pueden demostrar ni proteger frente a regresiones. |
| Presentar la respuesta del modelo sin fuentes | El usuario deja de poder verificarla y, con el primer error, deja de confiar. |

---

## ✅ Lista de comprobación para cualquier cambio importante

Antes de aprobar una mejora, responde:

- [ ] ¿Qué **punto de control** cambia (ingesta, almacén, recuperación o proveedor)?
- [ ] ¿Cómo afecta a la **calidad**? ¿Con qué métrica se comprueba?
- [ ] ¿Cómo afecta al **coste** por documento y por pregunta?
- [ ] ¿Cambia **qué datos salen** de la infraestructura del cliente?
- [ ] ¿Qué pasa si **falla a mitad**? ¿El estado queda recuperable?
- [ ] ¿Un ingeniero nuevo podría **entenderlo** leyendo el código?

---

## En una frase

> **Un buen sistema RAG no es el que suena más inteligente, sino el que encuentra la evidencia correcta, respeta quién puede verla y deja claro de dónde sale cada respuesta.**
