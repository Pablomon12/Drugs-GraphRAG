# Farmacos GraphRAG

GraphRAG sobre `farmacos_aprobados.csv` usando Neo4j, FastAPI, OpenAI y el paquete oficial `neo4j-graphrag`. El objetivo es responder preguntas del dominio solo con evidencia recuperada del grafo cargado.

## Por que esta arquitectura

El CSV contiene fármacos, marcas, tipos, indicaciones, dianas, símbolos aprobados, clases de diana y mecanismos de acción. Muchos campos son multivalor, por lo que cargar cada fila como texto plano perdería relaciones importantes.

Neo4j modela esas conexiones de forma explícita y permite devolver evidencia trazable por fila. OpenAI se usa para embeddings y redacción final, orquestado por `neo4j-graphrag` en la fase de pregunta. La respuesta se genera únicamente con el contexto recuperado desde Neo4j. Si no hay evidencia, la API debe abstenerse.

## Estructura

- `app/csv_parser.py`: parsea y normaliza `farmacos_aprobados.csv`.
- `app/neo4j_store.py`: crea constraints, índice vectorial e ingesta idempotente.
- `app/graph_rag.py`: configura `VectorCypherRetriever` y `GraphRAG` oficiales para recuperar evidencia y generar respuestas.
- `app/main.py`: API FastAPI.
- `scripts/ingest.py`: ingesta por CLI.
- `tests/`: pruebas de parsing y abstención.

## Configuracion

Crear `.env` desde `.env.example`:

```bash
cp .env.example .env
```

Editar al menos:

```bash
OPENAI_API_KEY=sk-...
NEO4J_PASSWORD=change-me-please
```

## Ejecucion con Docker

```bash
docker compose up --build
```

La API queda en `http://localhost:8000` y Neo4j Browser en `http://localhost:7474`.

Cargar datos:

```bash
curl -X POST http://localhost:8000/ingest
```

Preguntar:

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"Que dianas tiene ABATACEPT?","top_k":5}'
```

## Modelo del grafo

Nodos:

- `Drug`
- `TradeName`
- `DrugType`
- `Indication`
- `Target`
- `TargetClass`
- `Mechanism`
- `EvidenceRow`
- `SearchDocument`

Relaciones:

- `HAS_TRADE_NAME`
- `HAS_TYPE`
- `APPROVED_FOR`
- `TARGETS`
- `HAS_TARGET_CLASS`
- `HAS_MECHANISM`
- `SUPPORTED_BY`
- `HAS_SEARCH_DOCUMENT`

## Pruebas locales

```bash
uv run pytest
```

Estas pruebas no requieren Neo4j ni OpenAI.
