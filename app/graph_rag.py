from __future__ import annotations

from app.neo4j_store import Neo4jStore
from app.openai_client import OpenAIClient


class GraphRAGService:
    def __init__(self, store: Neo4jStore, openai_client: OpenAIClient):
        self.store = store
        self.openai_client = openai_client

    def ask(self, question: str, top_k: int) -> dict:
        query_embedding = self.openai_client.embed(question)
        evidence = self.store.vector_search(query_embedding, top_k=top_k)
        if not evidence:
            return {
                "answer": "No hay información suficiente en la base cargada para responder con veracidad.",
                "evidence": [],
                "cypher_queries": ["CALL db.index.vector.queryNodes(...)"],
            }

        answer = self.openai_client.answer(question, evidence)
        return {
            "answer": answer,
            "evidence": evidence,
            "cypher_queries": [
                "CALL db.index.vector.queryNodes('search_document_embedding', top_k, embedding)",
                "MATCH drug neighborhood: trade names, type, indications, targets, classes, mechanisms, evidence rows",
            ],
        }
