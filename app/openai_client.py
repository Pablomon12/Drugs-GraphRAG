from __future__ import annotations

from openai import OpenAI


class OpenAIClient:
    def __init__(self, api_key: str, chat_model: str, embedding_model: str):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required for GraphRAG generation")
        self.client = OpenAI(api_key=api_key)
        self.chat_model = chat_model
        self.embedding_model = embedding_model

    def embed(self, text: str) -> list[float]:
        response = self.client.embeddings.create(
            model=self.embedding_model,
            input=text,
        )
        return response.data[0].embedding

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embeddings.create(
            model=self.embedding_model,
            input=texts,
        )
        return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]

    def answer(self, question: str, evidence: list[dict]) -> str:
        system_prompt = (
            "Eres un asistente biomédico para un GraphRAG de fármacos aprobados. "
            "Responde en español usando exclusivamente la evidencia JSON aportada. "
            "No uses conocimiento externo. Si la evidencia no permite responder, di: "
            "'No hay información suficiente en la base cargada para responder con veracidad.'. "
            "Incluye los nombres de fármacos y datos relevantes, pero no inventes relaciones."
        )
        user_prompt = (
            f"Pregunta:\n{question}\n\n"
            f"Evidencia recuperada del grafo:\n{evidence}\n\n"
            "Redacta una respuesta breve, factual y trazable."
        )
        response = self.client.responses.create(
            model=self.chat_model,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.output_text.strip()
