from app.graph_rag import GraphRAGService


class EmptyStore:
    def vector_search(self, embedding, top_k):
        return []


class FakeOpenAIClient:
    def embed(self, text):
        return [0.1, 0.2, 0.3]

    def answer(self, question, evidence):
        return "should not be called"


def test_graph_rag_abstains_without_evidence():
    service = GraphRAGService(EmptyStore(), FakeOpenAIClient())

    response = service.ask("Que cura una enfermedad no presente?", top_k=3)

    assert response["evidence"] == []
    assert "No hay información suficiente" in response["answer"]
