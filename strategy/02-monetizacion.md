# 💰 Monetización: cómo convertir el MVP en ingresos

[← Volver a la estrategia](../strategy.md)

## La propuesta de valor

Las organizaciones ya tienen conocimiento útil, pero está **repartido** en políticas, manuales, tickets, informes, wikis y carpetas compartidas. Encontrar la respuesta correcta cuesta tiempo, depende de "preguntarle a quien sabe" y genera errores cuando alguien usa una versión antigua de un documento.

> 🎯 **El producto no vende el modelo. Vende acceso más rápido a información interna fiable, con la fuente siempre visible.**

Esta distinción importa comercialmente: el modelo de lenguaje es una pieza intercambiable (hoy Gemini, mañana otro), mientras que el valor diferencial está en la **ingesta correcta**, la **recuperación precisa**, los **permisos** y las **citas verificables**.

---

## Las cuatro vías de ingreso

### 1. 🤝 Consultoría de implantación

**Qué se vende:** adaptar el MVP al cliente: conectar sus fuentes de documentos, configurar las reglas de ingesta, elegir el modelo de embeddings, definir las políticas de acceso y desplegarlo en su entorno.

**Para quién:** empresas que quieren búsqueda interna pero no tienen capacidad de ingeniería para construirla.

| Aspecto | Detalle |
| :--- | :--- |
| Forma de cobro | Proyecto cerrado por fases (descubrimiento → piloto → despliegue) + bolsa de horas de soporte. |
| Qué hace falta del código | Formatos reales (PDF/DOCX), filtros por metadatos, despliegue documentado. |
| Ventaja | Ingresos desde el primer cliente; aprendizaje directo de problemas reales. |
| Riesgo | No escala: cada cliente exige horas de ingeniería. |

**Estructura recomendada de un piloto:**

1. **Descubrimiento:** elegir **un** caso de uso y **un** corpus acotado (por ejemplo, las 200 políticas internas de RR. HH.). Recoger 20–30 preguntas reales con su respuesta esperada.
2. **Línea base:** medir cuánto tarda hoy el equipo en responder esas preguntas.
3. **Implantación:** indexar el corpus y ajustar el troceado y `top_k` con las preguntas de evaluación.
4. **Uso real:** un grupo reducido de usuarios durante el piloto.
5. **Cierre:** presentar resultados medidos (tiempo ahorrado, % de respuestas correctas con fuente) y proponer la siguiente fase.

### 2. 📦 Paquete vertical

**Qué se vende:** en lugar de un "buscador semántico genérico", una solución para un **corpus y un flujo concretos**:

| Vertical | Corpus | Valor medible |
| :--- | :--- | :--- |
| Cumplimiento normativo | Políticas, procedimientos, normativa | Tiempo de respuesta a auditorías; uso de la versión vigente. |
| Ingeniería | Documentos de diseño, *postmortems*, runbooks | Tiempo de resolución de incidentes. |
| Respuesta a incidentes de seguridad | Procedimientos, playbooks | Tiempo hasta la primera acción correcta. |
| Legal | Contratos, cláusulas tipo | Tiempo de revisión; localización de cláusulas. |
| Incorporación de empleados | Manuales, FAQs internas | Preguntas repetidas al equipo de RR. HH. |
| Soporte al cliente | Base de conocimiento, tickets resueltos | Tiempo medio de resolución; escalados evitados. |

**Por qué funciona:** la propuesta de valor se vuelve **concreta y medible**, la demo usa documentos parecidos a los del cliente y la venta es más corta. Además, cada vertical permite preconfigurar metadatos, plantillas de prompt y preguntas de evaluación.

**Recomendación:** empezar por **cumplimiento y políticas internas**. Es el caso más cercano a los documentos de ejemplo del proyecto (`travel_policy.md`, `security_policy.md`), los documentos son textuales, el valor de citar la fuente exacta es evidente y existe en empresas de cualquier sector.

### 3. 🏢 Paquete on-premise o nube privada

**Qué se vende:** el sistema desplegado **dentro de la infraestructura del cliente**, con licencia anual y soporte.

**Para quién:** legal, salud, industria y grandes empresas que no pueden enviar documentos sensibles a APIs externas.

> ⚠️ **Tensión actual:** la versión de este repositorio envía a Gemini **todo** el contenido (embeddings de cada documento, consultas y preguntas). Tal como está, **no se puede vender** a estos clientes.

**Qué hace falta:** la **frontera de proveedores** ([Próximos pasos §6](05-proximos-pasos.md#6-interfaz-de-proveedores-ollama--gemini)) para ofrecer:

- **Embeddings locales** (un modelo de sentence-transformers que corre en la máquina del cliente).
- **Generación local** con Ollama, que mantiene la redacción de respuestas dentro de su infraestructura.
- **Gemini como opción**, no como requisito, para clientes que prefieran más calidad y acepten el proveedor externo.

Bien planteada, la opción local es una **ventaja comercial**, no una concesión: "tus documentos nunca salen de tu red".

| Aspecto | Detalle |
| :--- | :--- |
| Forma de cobro | Licencia anual por instancia o por número de usuarios + soporte + actualizaciones. |
| Qué hace falta del código | Proveedores locales, permisos, instalación reproducible (contenedores), documentación de hardware. |
| Ventaja | Clientes con presupuesto alto y pocas alternativas que respeten su privacidad. |
| Riesgo | Soporte complejo (cada entorno es distinto); la calidad depende del hardware del cliente. |

### 4. ☁️ Suscripción gestionada (SaaS)

**Qué se vende:** el proveedor aloja la aplicación, supervisa la ingesta, mantiene Qdrant, gestiona las versiones de modelo y ofrece soporte.

| Dimensión de precio | Cuándo encaja |
| :--- | :--- |
| Por documentos o fragmentos indexados | Corpus grandes y estables. |
| Por usuario | Uso amplio dentro de la organización. |
| Por espacio de trabajo (*workspace*) | Departamentos con corpus separados. |
| Por consultas mensuales | Uso intensivo e irregular. |
| Combinado (plan base + uso) | La opción más habitual: un plan con un volumen incluido y exceso por uso. |

**Qué hace falta del código:** casi todo lo que hoy es un límite: multiusuario con aislamiento por cliente, ingesta en segundo plano, observabilidad, versionado y reindexado, conectores y un panel de administración. Por eso es la **última** vía en activarse.

---

## 🗺️ Orden recomendado

```text
 ┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
 │ 1. Consultoría   │──►│ 2. Vertical      │──►│ 3. On-premise    │──►│ 4. SaaS          │
 │ pilotos pagados  │   │ oferta repetible │   │ clientes         │   │ ingresos         │
 │                  │   │                  │   │ regulados        │   │ recurrentes      │
 └──────────────────┘   └──────────────────┘   └──────────────────┘   └──────────────────┘
   Fase 1 técnica         Fase 1–2               Fase 0 + 2             Fase 3
```

- La **consultoría** financia el desarrollo y enseña qué piden los clientes de verdad.
- Los pilotos repetidos en el mismo sector se convierten en un **paquete vertical**.
- La **frontera de proveedores** (Fase 0) abre el mercado **on-premise** sin reescribir la recuperación.
- El **SaaS** llega cuando el producto ya está estandarizado y las operaciones son maduras.

---

## 🧮 Economía unitaria

Antes de fijar precios hay que conocer el **coste por uso**. Con la arquitectura actual:

```text
 Coste por documento indexado  ≈  nº de fragmentos × coste de embedding por fragmento
 Coste por /search             ≈  1 embedding de consulta
 Coste por /ask                ≈  1 embedding de consulta
                                 + tokens de entrada (prompt: reglas + top_k fragmentos + pregunta)
                                 + tokens de salida (respuesta)
 Coste fijo                    ≈  infraestructura (servidor de la API, Qdrant, almacenamiento) + soporte
```

**Palancas para reducir el coste:**

| Palanca | Efecto |
| :--- | :--- |
| Menos fragmentos en el prompt (`top_k` + reranker) | Menos tokens de entrada por pregunta. |
| Modelo de generación más pequeño para preguntas simples | Menor coste por respuesta. |
| Embeddings locales | El coste de indexar y buscar pasa a ser de infraestructura, no por uso. |
| Caché de preguntas frecuentes | Evita llamadas repetidas al modelo. |
| `/search` en lugar de `/ask` cuando basta con ver la fuente | Una llamada de embedding en vez de dos llamadas. |

> 💡 **Tip:** registrar tokens y coste por petición ([Límites §10](01-limitaciones.md#10--observabilidad-limitada-a-logs-básicos)) es requisito para cualquier precio basado en uso. Sin ese dato, el margen es una suposición.

---

## 📊 Cómo medir el valor para el cliente

El cliente paga por un resultado, no por una tecnología. Cada piloto debe medir:

| Indicador | Cómo se mide |
| :--- | :--- |
| ⏱️ Tiempo ahorrado | Tiempo para encontrar una respuesta antes y después, con las mismas preguntas. |
| ✅ Respuestas correctas con fuente | % de preguntas del conjunto de evaluación respondidas correctamente y con la cita adecuada. |
| 📈 Adopción | Usuarios activos por semana; preguntas por usuario. |
| 🔁 Preguntas repetidas evitadas | Reducción de consultas al equipo experto (RR. HH., legal, soporte). |
| 🙋 Confianza | % de respuestas marcadas como útiles por los usuarios. |

---

## ⚠️ Riesgos comerciales

| Riesgo | Mitigación |
| :--- | :--- |
| "Ya tenemos un chatbot de IA genérico" | Insistir en lo que un chatbot genérico no da: documentos propios, permisos, citas verificables, despliegue privado. |
| El cliente no confía en enviar documentos fuera | Opción local (on-premise) y explicación clara de qué datos salen y cuáles no. |
| Respuestas incorrectas en la demo | Corpus de demo curado y conjunto de evaluación; mostrar siempre las fuentes. |
| Márgenes que se erosionan con el uso | Medir coste por petición desde el piloto; precios con volumen incluido + exceso. |
| Cada cliente pide algo distinto | Verticalizar: decir "no" a lo que se sale del vertical elegido. |
