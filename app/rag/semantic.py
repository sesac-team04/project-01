"""Re-rank a small, already eligible candidate set using the team vector store."""

import hashlib
from pathlib import Path
from threading import Lock

from src.search.schemas import HybridSearchCandidate
from src.search.vector_store import OpenAIPlaceVectorStore


class SemanticReranker:
    def __init__(self, model_name: str, cache_dir: Path) -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.lock = Lock()

    def select(self, candidates: list[HybridSearchCandidate], query: str) -> HybridSearchCandidate:
        docs = [candidate.place for candidate in candidates]
        cache_key = hashlib.sha256(",".join(sorted(doc.place_id for doc in docs)).encode()).hexdigest()[:16]
        cache_path = self.cache_dir / f"preview-{cache_key}.npz"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with self.lock:
            store = OpenAIPlaceVectorStore(model_name=self.model_name, cache_path=cache_path, batch_size=3)
            store.load_or_build(docs)
            scores = dict(store.search_similar(query, top_k=len(docs)))
        return max(candidates, key=lambda candidate: scores.get(candidate.place.place_id, -1.0))
