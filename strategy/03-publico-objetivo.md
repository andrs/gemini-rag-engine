# 🎯 Público objetivo: a quién vender primero

[← Volver a la estrategia](../strategy.md)

## El perfil general

El cliente ideal es una organización que **ya ha producido mucho conocimiento en texto** pero todavía depende de:

- 🔍 navegar a mano por carpetas compartidas,
- 🗂️ el buscador por palabras de su gestor documental,
- 🙋 preguntar a "la persona que sabe".

Lo que necesita **no es conversación genérica**, sino **recuperación fiable sobre un corpus controlado**, con la fuente visible.

---

## Segmentos

| Segmento | Documentos típicos | Dolor principal | Sensibilidad de los datos |
| :--- | :--- | :--- | :--- |
| 💼 Consultoras | Propuestas, informes, metodologías | Reutilizar trabajo previo | Media |
| ⚖️ Despachos de abogados | Contratos, dictámenes, cláusulas | Encontrar precedentes y cláusulas exactas | **Muy alta** |
| 🛠️ Equipos de ingeniería | Diseños, *postmortems*, runbooks | Conocimiento disperso; incidentes repetidos | Media |
| 🛡️ Equipos de seguridad | Políticas, playbooks de incidentes | Actuar rápido y según el procedimiento vigente | Alta |
| 👥 Recursos humanos | Políticas, convenios, manuales | Las mismas preguntas una y otra vez | Alta (datos personales) |
| 🏦 Aseguradoras | Condiciones de pólizas, procedimientos | Consultar condiciones exactas | Alta |
| 🎧 Soporte técnico | Base de conocimiento, tickets resueltos | Tiempo de resolución | Media |

La columna de **sensibilidad** decide la configuración del proveedor ([estrategia, decisión 2](../strategy.md#2-️-la-migración-a-gemini-creó-una-tensión-que-hay-que-resolver)): con sensibilidad media se puede usar Gemini; con sensibilidad alta o muy alta hace falta la opción local.

---

## 🥇 Primer mercado: pymes

Las pequeñas y medianas empresas son el primer mercado más realista:

- ✅ Tienen **suficientes documentos** para sufrir el problema de encontrar información.
- ✅ **No tienen** un equipo de plataforma capaz de construir un sistema RAG completo.
- ✅ Deciden rápido: pocas personas aprueban la compra.
- ✅ Una arquitectura ligera (FastAPI, SQLite, Qdrant y un LLM) es **fácil de entender, adoptar y mantener** para un equipo pequeño de IT, mucho más que una plataforma empresarial.

**Limitación a tener en cuenta:** las pymes tienen menos presupuesto y suelen preferir un servicio gestionado a mantener infraestructura propia. Para ellas, la consultoría inicial debe dejar el sistema **funcionando y documentado**, con un soporte posterior acotado.

---

## 🏢 Grandes organizaciones: entrar por un departamento

En una gran empresa, vender "un buscador para toda la organización" implica ciclos de venta largos, muchos interlocutores y requisitos de seguridad exigentes. La estrategia es **entrar por un departamento** y expandirse:

```text
 1. Un departamento con un dolor claro     (p. ej., seguridad: políticas y procedimientos)
          │
          ▼
 2. Resultado medido y visible              (tiempo de respuesta a incidentes)
          │
          ▼
 3. Segundo departamento con su corpus      (ingeniería: postmortems; soporte: base de conocimiento)
          │
          ▼
 4. Plataforma compartida con permisos      (cada departamento ve solo lo suyo)
```

| Departamento | Corpus | Primer caso de uso |
| :--- | :--- | :--- |
| Ingeniería | Diseños, *postmortems* | "¿Ya tuvimos este incidente antes? ¿Cómo se resolvió?" |
| Seguridad | Políticas, procedimientos | "¿Qué hago ante este tipo de incidente?" |
| Éxito de cliente / soporte | Documentación de soporte | "¿Cómo se configura X para este cliente?" |

El requisito que **siempre** aparece en este camino es el de los **permisos por departamento** ([Límites §4](01-limitaciones.md#4--sin-autenticación-autorización-ni-aislamiento-por-usuario)): sin ellos, no se puede pasar del paso 3.

---

## ✅ Cómo reconocer un buen cliente (cualificación)

Un cliente es buen candidato si cumple **la mayoría** de estas condiciones:

| # | Pregunta | Por qué importa |
| :--- | :--- | :--- |
| 1 | ¿Tiene al menos varios cientos de documentos de texto sobre un mismo tema? | Con pocos documentos, una carpeta bien organizada basta. |
| 2 | ¿Hay preguntas que se repiten y alguien pierde tiempo respondiéndolas? | Es el dolor que el producto resuelve y lo que permite medir el ahorro. |
| 3 | ¿Los documentos están en formatos de texto (no solo escaneados)? | El OCR añade coste y errores. |
| 4 | ¿Hay un responsable con capacidad de decisión y un caso de uso concreto? | Sin un dueño, el piloto no avanza. |
| 5 | ¿Está claro qué datos pueden salir de su red y cuáles no? | Determina si se usa Gemini o la opción local. |
| 6 | ¿Acepta medir resultados (preguntas de evaluación, tiempos antes/después)? | Sin medición no hay caso de negocio para renovar. |

### Puntuación de segmentos

Valoración orientativa de 1 (bajo) a 3 (alto) para elegir el primer vertical:

| Segmento | Dolor | Volumen de texto | Facilidad técnica | Ciclo de venta corto | Total |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Políticas internas / cumplimiento (pyme) | 3 | 2 | 3 | 3 | **11** |
| Soporte técnico | 3 | 3 | 2 | 2 | **10** |
| Ingeniería (departamento) | 2 | 3 | 3 | 2 | **10** |
| Seguridad (departamento) | 3 | 2 | 3 | 2 | **10** |
| Legal | 3 | 3 | 1 | 1 | **8** |
| Aseguradoras | 2 | 3 | 1 | 1 | **7** |

> 💡 Legal y aseguradoras tienen un gran dolor y mucho presupuesto, pero exigen despliegue local, permisos y citas a nivel de página. Son un **segundo objetivo**, cuando las fases 0 y 2 estén completas.

---

## 🚫 Quién **no** es el cliente (todavía)

- Organizaciones que buscan un **chatbot de conversación general**: el producto responde sobre sus documentos, no sobre cualquier tema.
- Corpus formados sobre todo por **imágenes, planos o tablas complejas**: el pipeline actual es de texto.
- Clientes que necesitan **multiusuario con permisos desde el primer día**, antes de que exista la Fase 2.
- Casos en los que una respuesta incorrecta tiene **consecuencias graves inmediatas** (diagnóstico médico, asesoramiento legal final) sin revisión humana. El sistema ayuda a **encontrar** la evidencia; la decisión sigue siendo de una persona.
