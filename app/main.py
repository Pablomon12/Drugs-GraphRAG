from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.csv_parser import parse_csv
from app.graph_rag import GraphRAGService
from app.neo4j_store import Neo4jStore
from app.openai_client import OpenAIClient

app = FastAPI(title="Farmacos GraphRAG", version="0.1.0")


class AskRequest(BaseModel):
    question: str = Field(min_length=3)
    top_k: int | None = Field(default=None, ge=1, le=25)


class AskResponse(BaseModel):
    answer: str
    evidence: list[dict]
    cypher_queries: list[str]


def get_store(settings: Settings = Depends(get_settings)) -> Neo4jStore:
    return Neo4jStore(
        uri=settings.neo4j_uri,
        user=settings.neo4j_user,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )


def get_openai_client(settings: Settings = Depends(get_settings)) -> OpenAIClient:
    return OpenAIClient(
        api_key=settings.openai_api_key,
        chat_model=settings.openai_chat_model,
        embedding_model=settings.openai_embedding_model,
    )


@app.get("/health")
def health(settings: Settings = Depends(get_settings)) -> dict:
    store = get_store(settings)
    try:
        store.verify()
    finally:
        store.close()
    return {"status": "ok", "neo4j": "ok"}


@app.get("/schema")
def schema(settings: Settings = Depends(get_settings)) -> dict:
    store = get_store(settings)
    try:
        return store.schema_summary()
    finally:
        store.close()


@app.post("/ingest")
def ingest(settings: Settings = Depends(get_settings)) -> dict:
    csv_path = Path(settings.csv_path)
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail=f"CSV not found: {csv_path}")

    rows = parse_csv(csv_path)
    store = get_store(settings)
    try:
        openai_client = get_openai_client(settings)
    except ValueError as exc:
        store.close()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        return store.ingest_rows(
            rows=rows,
            embedder=openai_client.embed_many,
            source_file=csv_path.name,
        )
    finally:
        store.close()


@app.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest, settings: Settings = Depends(get_settings)) -> dict:
    store = get_store(settings)
    try:
        service = GraphRAGService(
            store=store,
            api_key=settings.openai_api_key,
            chat_model=settings.openai_chat_model,
            embedding_model=settings.openai_embedding_model,
        )
    except ValueError as exc:
        store.close()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        return service.ask(payload.question, top_k=payload.top_k or settings.rag_top_k)
    finally:
        store.close()
