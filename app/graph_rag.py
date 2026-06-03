from __future__ import annotations

import json
from typing import Any

import neo4j
from neo4j_graphrag.embeddings import OpenAIEmbeddings
from neo4j_graphrag.generation import GraphRAG, RagTemplate
from neo4j_graphrag.llm import OpenAILLM
from neo4j_graphrag.retrievers import VectorCypherRetriever
from neo4j_graphrag.types import RetrieverResultItem

from app.neo4j_store import Neo4jStore


FALLBACK_ANSWER = "No hay información suficiente en la base cargada para responder con veracidad."

RETRIEVAL_QUERY = """
MATCH (drug:Drug)-[:HAS_SEARCH_DOCUMENT]->(node)
OPTIONAL MATCH (drug)-[:HAS_TRADE_NAME]->(trade:TradeName)
OPTIONAL MATCH (drug)-[:HAS_TYPE]->(drug_type:DrugType)
OPTIONAL MATCH (drug)-[:APPROVED_FOR]->(indication:Indication)
OPTIONAL MATCH (drug)-[:TARGETS]->(target:Target)
OPTIONAL MATCH (target)-[:HAS_TARGET_CLASS]->(target_class:TargetClass)
OPTIONAL MATCH (drug)-[:HAS_MECHANISM]->(mechanism:Mechanism)
OPTIONAL MATCH (drug)-[:SUPPORTED_BY]->(evidence:EvidenceRow)
RETURN
  score,
  drug.name AS drug,
  collect(DISTINCT trade.name) AS trade_names,
  collect(DISTINCT drug_type.name) AS drug_types,
  collect(DISTINCT indication.name) AS indications,
  collect(DISTINCT target { .name, .symbol }) AS targets,
  collect(DISTINCT target_class.name) AS target_classes,
  collect(DISTINCT mechanism.name) AS mechanisms,
  collect(DISTINCT evidence { .source_file, .source_row, .raw_json }) AS evidence_rows
ORDER BY score DESC
"""

PROMPT_TEMPLATE = RagTemplate(
    template=(
        "Contexto recuperado desde Neo4j:\n"
        "{context}\n\n"
        "Ejemplos:\n"
        "{examples}\n\n"
        "Pregunta:\n"
        "{query_text}\n\n"
        "Respuesta:"
    ),
    expected_inputs=["context", "query_text", "examples"],
    system_instructions=(
        "Eres un asistente biomédico para un GraphRAG de fármacos aprobados. "
        "Responde en español usando exclusivamente la evidencia JSON aportada. "
        "No uses conocimiento externo. Si la evidencia no permite responder, di: "
        f"'{FALLBACK_ANSWER}'. "
        "Incluye los nombres de fármacos y datos relevantes, pero no inventes relaciones."
    ),
)


class GraphRAGService:
    def __init__(
        self,
        store: Neo4jStore,
        api_key: str,
        chat_model: str,
        embedding_model: str,
        rag_pipeline: GraphRAG | None = None,
    ):
        if not api_key and rag_pipeline is None:
            raise ValueError("OPENAI_API_KEY is required for GraphRAG generation")
        self.store = store
        self.rag = rag_pipeline or _build_rag_pipeline(
            store=store,
            api_key=api_key,
            chat_model=chat_model,
            embedding_model=embedding_model,
        )

    def ask(self, question: str, top_k: int) -> dict:
        response = self.rag.search(
            query_text=question,
            retriever_config={"top_k": top_k},
            return_context=True,
            response_fallback=FALLBACK_ANSWER,
        )
        evidence = _extract_evidence(response.retriever_result)
        return {
            "answer": response.answer,
            "evidence": evidence,
            "cypher_queries": [
                "CALL db.index.vector.queryNodes('search_document_embedding', top_k, embedding)",
                "MATCH drug neighborhood: trade names, type, indications, targets, classes, mechanisms, evidence rows",
            ],
        }


def _build_rag_pipeline(
    store: Neo4jStore,
    api_key: str,
    chat_model: str,
    embedding_model: str,
) -> GraphRAG:
    embedder = OpenAIEmbeddings(model=embedding_model, api_key=api_key)
    retriever = VectorCypherRetriever(
        driver=store.driver,
        index_name="search_document_embedding",
        retrieval_query=RETRIEVAL_QUERY,
        embedder=embedder,
        result_formatter=_format_retriever_record,
        neo4j_database=store.database,
    )
    llm = OpenAILLM(
        model_name=chat_model,
        model_params={"temperature": 0},
        api_key=api_key,
    )
    return GraphRAG(retriever=retriever, llm=llm, prompt_template=PROMPT_TEMPLATE)


def _format_retriever_record(record: neo4j.Record) -> RetrieverResultItem:
    evidence = record.data()
    return RetrieverResultItem(
        content=json.dumps(evidence, ensure_ascii=False, default=str),
        metadata=evidence,
    )


def _extract_evidence(retriever_result: Any) -> list[dict[str, Any]]:
    if not retriever_result:
        return []
    return [item.metadata or {} for item in retriever_result.items]
