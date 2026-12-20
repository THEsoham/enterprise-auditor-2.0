import time

from dotenv import load_dotenv

from app import diagnostics, llm

load_dotenv()


class EmbeddingService:
    """Text embeddings from the local model server (see app/llm.py)."""

    def __init__(self, model: str | None = None):
        self.client = llm.client()
        self.model = model or llm.embedding_model()

    def embed(self, text: str) -> list[float]:
        start = time.perf_counter()
        response = self.client.embeddings.create(
            model=self.model,
            input=text,
        )
        self._record(start, response, 1)

        return response.data[0].embedding

    def _record(self, start: float, response, texts: int) -> None:
        """Measurement only: time and tokens of one embedding call."""
        usage = getattr(response, "usage", None)
        diagnostics.record("embed_call", model=self.model, texts=texts,
                           seconds=round(time.perf_counter() - start, 3),
                           prompt_tokens=getattr(usage, "prompt_tokens", None))

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        # Batch in chunks of 64, small enough for a local model server
        batch_size = 64
        results: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            start = time.perf_counter()
            response = self.client.embeddings.create(
                model=self.model,
                input=batch,
            )
            self._record(start, response, len(batch))
            results.extend([item.embedding for item in response.data])

        return results
