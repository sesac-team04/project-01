"""Cross-Encoder 재정렬 모듈 (BAAI/bge-reranker-v2-m3, WBS 5.3).

- 1차 검색 후보(기본 8개)를 Cross-Encoder로 정밀 비교해 상위 K개(기본 3개)로 재정렬한다.
- LangChain Runnable 체인에 연결할 수 있도록 RunnableLambda 래퍼를 함께 제공한다.

담당: 검색·RAG
참고 강의: Day31 app/rag/reranker.py
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from functools import lru_cache
from typing import Any, Protocol

from langchain_core.runnables import RunnableLambda

from app.rag.documents import HybridSearchCandidate

DEFAULT_RERANKER_MODEL_NAME = "BAAI/bge-reranker-v2-m3"


class _CrossEncoderBackend(Protocol):
    def predict(
        self,
        sentences: list[tuple[str, str]],
        *,
        batch_size: int = 16,
        show_progress_bar: bool = False,
    ) -> Sequence[float]: ...


def build_candidate_rerank_text(candidate: HybridSearchCandidate, max_chars: int = 600) -> str:
    """Cross-Encoder 입력용 매장 요약 + 근거 리뷰 텍스트를 구성합니다."""
    doc = candidate.place
    menus = ", ".join(m.menu_name for m in doc.representative_menus[:5])
    evidences = " | ".join(ev.review_text for ev in candidate.evidence_reviews[:3] if ev.review_text)
    parts = [
        f"{doc.place_name} ({doc.category or '음식점'})",
        f"메뉴: {menus}" if menus else "",
        f"근거리뷰: {evidences}" if evidences else doc.summary_text,
    ]
    joined = " / ".join(p for p in parts if p).strip()
    return joined[:max_chars]


class CrossEncoderReranker:
    """BAAI/bge-reranker-v2-m3 기반 후보 재정렬기."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        batch_size: int = 16,
        backend: _CrossEncoderBackend | None = None,
    ) -> None:
        self.model_name = (
            model_name
            or os.getenv("LOCAL_RERANKER_MODEL")
            or DEFAULT_RERANKER_MODEL_NAME
        )
        self.batch_size = batch_size
        self._backend = backend

    def _get_backend(self) -> _CrossEncoderBackend:
        if self._backend is None:
            from sentence_transformers import CrossEncoder

            self._backend = CrossEncoder(self.model_name)
        return self._backend

    def score_pairs(self, query: str, documents: Sequence[str]) -> list[float]:
        """(질의, 문서) 쌍마다 재정렬 점수를 반환합니다."""
        if not documents:
            return []
        pairs = [(query, doc) for doc in documents]
        scores = self._get_backend().predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )
        return [float(s) for s in scores]

    def rerank(
        self,
        query: str,
        candidates: Sequence[HybridSearchCandidate],
        *,
        candidate_limit: int = 8,
        top_k: int = 3,
    ) -> list[HybridSearchCandidate]:
        """상위 candidate_limit개 후보를 재정렬해 top_k개를 반환합니다."""
        if not candidates or top_k <= 0:
            return []

        pool = list(candidates[: max(candidate_limit, 1)])
        texts = [build_candidate_rerank_text(c) for c in pool]
        scores = self.score_pairs(query, texts)

        reranked = [
            cand.model_copy(update={"rerank_score": round(score, 6)})
            for cand, score in zip(pool, scores)
        ]
        reranked.sort(key=lambda c: c.rerank_score if c.rerank_score is not None else -1e9, reverse=True)
        return reranked[:top_k]

    def as_runnable(
        self,
        *,
        candidate_limit: int = 8,
        top_k: int = 3,
    ) -> RunnableLambda[dict[str, Any], dict[str, Any]]:
        """LangChain Runnable 체인에서 {'query': str, 'candidates': list}를 받아 재정렬합니다."""

        def _run(payload: dict[str, Any]) -> dict[str, Any]:
            reranked = self.rerank(
                str(payload.get("query", "")),
                payload.get("candidates", []),
                candidate_limit=int(payload.get("candidate_limit", candidate_limit)),
                top_k=int(payload.get("top_k", top_k)),
            )
            return {**payload, "candidates": reranked}

        return RunnableLambda(_run)


@lru_cache(maxsize=2)
def get_cross_encoder_reranker(model_name: str | None = None) -> CrossEncoderReranker:
    """서버 Lifespan 등에서 1회 로드해 재사용할 싱글턴 Reranker를 반환합니다."""
    return CrossEncoderReranker(model_name=model_name)
