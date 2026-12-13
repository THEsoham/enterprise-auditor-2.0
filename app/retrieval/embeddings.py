from dotenv import load_dotenv

from app import llm

load_dotenv()


class EmbeddingService:
    """Text embeddings from the local model server (see app/llm.py)."""

    def __init__(self, model: str | None = None):
        self.client = llm.client()
        self.model = model or llm.embedding_model()

    def embed(self, text: str) -> list[float]:
        response = self.client.embeddings.create(
            model=self.model,
            input=text,
        )

        return response.data[0].embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        # Batch in chunks of 64, small enough for a local model server
        batch_size = 64
        results: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = self.client.embeddings.create(
                model=self.model,
                input=batch,
            )
            results.extend([item.embedding for item in response.data])

        return results
