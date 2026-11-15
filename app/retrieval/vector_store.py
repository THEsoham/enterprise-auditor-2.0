import os
from pathlib import Path

import chromadb

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class VectorStore:

    def __init__(
        self,
        persist_directory: str | None = None,
        collection_name: str = "enterprise_auditor"
    ):
        # Resolve relative paths against the project root, not the current working directory
        persist_directory = PROJECT_ROOT / (
            persist_directory or os.getenv("CHROMA_PERSIST_DIRECTORY", "data/indexes/chroma")
        )
        persist_directory.mkdir(
            parents=True,
            exist_ok=True
        )

        self.client = chromadb.PersistentClient(
            path=str(persist_directory)
        )

        self.collection = self.client.get_or_create_collection(
            name=collection_name
        )

    def reset(self) -> None:
        self.client.delete_collection(
            self.collection.name
        )

        self.collection = self.client.get_or_create_collection(
            name=self.collection.name
        )

    def add_chunks(
        self,
        chunks: list[dict],
        embeddings: list[list[float]]
    ) -> None:

        self.collection.upsert(
            ids=[
                chunk["chunk_id"]
                for chunk in chunks
            ],

            documents=[
                chunk["text"]
                for chunk in chunks
            ],

            embeddings=embeddings,

            metadatas=[
                {
                    "page_number": chunk["page_number"],
                    "section": chunk.get("section") or "",
                    "source": chunk["metadata"].get(
                        "source",
                        "pdf"
                    ),
                    # Chunks can run over a page break; these let quotes be cited to their own page
                    "end_page": chunk.get("end_page") or chunk["page_number"],
                    "page_map": chunk["metadata"].get("page_map", ""),
                    # Context line and optional summary, embedded with the chunk (see contextualizer)
                    "context": chunk["metadata"].get("context", ""),
                    "summary": chunk["metadata"].get("summary", ""),
                }
                for chunk in chunks
            ],
        )

    def search(
        self,
        query_embedding: list[float],
        n_results: int = 5
    ) -> dict:

        return self.collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results
        )