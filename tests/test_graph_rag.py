from types import SimpleNamespace

from app.graph_rag import RETRIEVAL_QUERY, GraphRAGService


class FakeStore:
    driver = None
    database = "neo4j"


class FakeRagPipeline:
    def __init__(self, items, answer="answer"):
        self.items = items
        self.answer = answer
        self.calls = []

    def search(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            answer=self.answer,
            retriever_result=SimpleNamespace(items=self.items),
        )


def test_graph_rag_abstains_without_evidence():
    rag = FakeRagPipeline([], answer="No hay información suficiente en la base cargada para responder con veracidad.")
    service = GraphRAGService(
        FakeStore(),
        api_key="test-key",
        chat_model="test-chat",
        embedding_model="test-embedding",
        rag_pipeline=rag,
    )

    response = service.ask("Que cura una enfermedad no presente?", top_k=3)

    assert response["evidence"] == []
    assert "No hay información suficiente" in response["answer"]
    assert rag.calls[0]["retriever_config"] == {"top_k": 3}
    assert rag.calls[0]["return_context"] is True


def test_graph_rag_returns_retriever_metadata_as_evidence():
    evidence = {"drug": "ABATACEPT", "targets": [{"name": "T-cell surface glycoprotein CD80"}]}
    rag = FakeRagPipeline([SimpleNamespace(metadata=evidence)], answer="ABATACEPT tiene evidencia.")
    service = GraphRAGService(
        FakeStore(),
        api_key="test-key",
        chat_model="test-chat",
        embedding_model="test-embedding",
        rag_pipeline=rag,
    )

    response = service.ask("Que dianas tiene ABATACEPT?", top_k=5)

    assert response["answer"] == "ABATACEPT tiene evidencia."
    assert response["evidence"] == [evidence]
    assert "search_document_embedding" in response["cypher_queries"][0]


def test_retrieval_query_expands_search_document_neighborhood():
    assert "(drug:Drug)-[:HAS_SEARCH_DOCUMENT]->(node)" in RETRIEVAL_QUERY
    assert "HAS_TRADE_NAME" in RETRIEVAL_QUERY
    assert "APPROVED_FOR" in RETRIEVAL_QUERY
    assert "SUPPORTED_BY" in RETRIEVAL_QUERY
