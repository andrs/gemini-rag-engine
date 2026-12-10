# Carpetas del proyecto

Qué hay en cada carpeta y cuáles puedes tocar.

| Carpeta | Para qué sirve | ¿Se versiona en git? | ¿Puedo copiar archivos? |
| :--- | :--- | :--- | :--- |
| `inbox/` | **Carpeta de entrada**: dejas aquí tus `.txt`/`.md` para indexarlos | No (solo `.gitkeep`) | **Sí** |
| `example_documents/` | Corpus de ejemplo (3 políticas) | Sí | Sí, pero son los ejemplos del repo |
| `scripts/` | Utilidades, p. ej. `ingest_folder.py` | Sí | No hace falta |
| `app/storage/uploaded_docs/` | Copias que guarda la API al subir (`{id}_{nombre}`) | No | **No** (la gestiona la app) |
| `data/` | Estado: `app.db` (SQLite) y `qdrant/` (vectores) | No | **No** |

## Cómo usar `inbox/`

Copiar un archivo a `inbox/` **no lo indexa por sí solo**: la app no vigila la carpeta.
Después hay que ejecutar el script, que sube a la API todos los archivos de la carpeta.

1. Arranca la API (necesita Qdrant y `GEMINI_API_KEY`):

   ```bash
   uv run uvicorn app.main:app --reload
   ```

2. Copia tus documentos a `inbox/`:

   ```bash
   cp ~/mis_docs/*.md inbox/
   ```

3. En otra terminal, indexa la carpeta:

   ```bash
   uv run python scripts/ingest_folder.py
   ```

   Salida de ejemplo:

   ```
   indexed security_policy.md (1 chunks)
   skip    travel_policy.md (already indexed)
   FAILED  vacio.md: 400 {"detail":"Document is empty."}
   ```

4. Comprueba que se indexaron: `curl localhost:8000/documents | jq` o haz una pregunta a `/ask`.

### Opciones del script

```bash
uv run python scripts/ingest_folder.py example_documents      # otra carpeta
uv run python scripts/ingest_folder.py inbox --api http://localhost:8000
```

### Reglas

- Solo `.txt` y `.md` en UTF-8. Otros archivos se ignoran; los vacíos devuelven 400.
- **No se repite lo ya indexado**: si ya existe un documento `indexed` con el mismo nombre, se omite. Puedes volver a ejecutar el script sin crear duplicados.
- Si cambias el contenido de un archivo con el mismo nombre, se omitirá. Para reindexarlo, borra el anterior (`DELETE /documents/{id}`) y vuelve a ejecutar el script.
- Es secuencial y cada archivo hace llamadas a Gemini, así que una carpeta grande tarda.
- El script usa la API (`POST /documents/upload`) y no toca SQLite ni Qdrant directamente, por eso la API debe estar en marcha.
- Los archivos de `inbox/` **no se suben a git** (documentos privados). Se quedan en tu máquina.

## Qué NO hacer

- No copies archivos a `app/storage/uploaded_docs/` ni a `data/`: no se registran en SQLite ni en Qdrant, así que `/search` y `/ask` no los ven, y pueden dejar archivos huérfanos o corromper la base.
