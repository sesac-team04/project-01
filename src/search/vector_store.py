"""OpenAI Embedding Cache & Stage 1 Hybrid (Keyword + Vector RRF) Search.

842개 매장 요약 문서(PlaceSearchDocument.summary_text)를 OpenAI 임베딩 API로
변환하고, outputs/cache/place_embeddings_openai.npz에 증분 캐싱합니다.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Sequence

import numpy as np
from dotenv import load_dotenv
from openai import OpenAI

from src.search.csv_repository import InMemoryHybridSearchRepository, _tokenize
from src.search.schemas import (
    DEFAULT_CONTEXT_CHARS,
    DEFAULT_CONTEXT_K,
    HybridSearchCandidate,
    PlaceContextCard,
    PlaceSearchDocument,
    SearchContextPayload,
    SearchQueryInput,
)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CACHE_PATH = _PROJECT_ROOT / "outputs" / "cache" / "place_embeddings_openai.npz"


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _l2_normalize_rows(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return (mat / norms).astype(np.float32)


class OpenAIPlaceVectorStore:
    """매장 요약 문서 임베딩 생성·증분 캐시·코사인 유사도 검색기."""

    def __init__(
        self,
        model_name: str | None = None,
        cache_path: str | Path | None = None,
        batch_size: int = 100,
    ) -> None:
        load_dotenv(_PROJECT_ROOT / ".env")
        self.model_name = (
            model_name
            or os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip()
            or "text-embedding-3-small"
        )
        self.cache_path = Path(cache_path) if cache_path is not None else _DEFAULT_CACHE_PATH
        self.batch_size = batch_size
        self._client = OpenAI()

        self.place_ids: list[str] = []
        self.id_to_index: dict[str, int] = {}
        self.embeddings: np.ndarray | None = None

    def _embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, 0), dtype=np.float32)

        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            resp = self._client.embeddings.create(model=self.model_name, input=batch)
            ordered = sorted(resp.data, key=lambda d: d.index)
            vectors.extend(item.embedding for item in ordered)

        arr = np.asarray(vectors, dtype=np.float32)
        return _l2_normalize_rows(arr)

    def load_or_build(self, docs: Sequence[PlaceSearchDocument]) -> tuple[int, int]:
        """캐시에서 임베딩을 로드하고, 신규/변경된 매장만 증분 임베딩합니다.

        Returns:
            (reused_count, newly_embedded_count)
        """
        cached_map: dict[str, tuple[str, np.ndarray]] = {}
        if self.cache_path.exists():
            with np.load(self.cache_path, allow_pickle=False) as data:
                cached_model = str(data["model_name"].item())
                if cached_model == self.model_name:
                    c_ids = data["place_ids"].tolist()
                    c_hashes = data["summary_hashes"].tolist()
                    c_embs = data["embeddings"]
                    for pid, h, vec in zip(c_ids, c_hashes, c_embs):
                        cached_map[str(pid)] = (str(h), vec)

        ordered_ids: list[str] = []
        ordered_hashes: list[str] = []
        vecs_by_pos: list[np.ndarray | None] = []
        missing_positions: list[int] = []
        missing_texts: list[str] = []

        for idx, doc in enumerate(docs):
            h = _hash_text(doc.summary_text)
            ordered_ids.append(doc.place_id)
            ordered_hashes.append(h)
            hit = cached_map.get(doc.place_id)
            if hit is not None and hit[0] == h:
                vecs_by_pos.append(hit[1])
            else:
                vecs_by_pos.append(None)
                missing_positions.append(idx)
                missing_texts.append(doc.summary_text)

        if missing_texts:
            new_vecs = self._embed_texts(missing_texts)
            for pos, vec in zip(missing_positions, new_vecs):
                vecs_by_pos[pos] = vec

        matrix = np.vstack([v for v in vecs_by_pos if v is not None]).astype(np.float32)
        matrix = _l2_normalize_rows(matrix)

        if missing_texts or not self.cache_path.exists():
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                self.cache_path,
                model_name=np.array(self.model_name),
                place_ids=np.array(ordered_ids),
                summary_hashes=np.array(ordered_hashes),
                embeddings=matrix,
            )

        self.place_ids = ordered_ids
        self.id_to_index = {pid: i for i, pid in enumerate(ordered_ids)}
        self.embeddings = matrix
        return len(docs) - len(missing_texts), len(missing_texts)

    def search_similar(
        self,
        query_text: str,
        allowed_ids: set[str] | None = None,
        top_k: int = 30,
    ) -> list[tuple[str, float]]:
        """질의와 코사인 유사도가 높은 상위 매장을 반환합니다."""
        if self.embeddings is None or not self.place_ids:
            return []

        q_vec = self._embed_texts([query_text])[0]
        scores = self.embeddings @ q_vec

        pairs: list[tuple[str, float]] = []
        for idx, pid in enumerate(self.place_ids):
            if allowed_ids is not None and pid not in allowed_ids:
                continue
            pairs.append((pid, float(scores[idx])))

        pairs.sort(key=lambda x: x[1], reverse=True)
        return pairs[:top_k]


class HybridPlaceSearchEngine:
    """키워드 검색 + OpenAI Vector 검색을 RRF로 결합한 하이브리드 엔진."""

    def __init__(
        self,
        keyword_repo: InMemoryHybridSearchRepository,
        vector_store: OpenAIPlaceVectorStore,
        rrf_k: int = 60,
        vector_weight: float = 1.2,
    ) -> None:
        self.keyword_repo = keyword_repo
        self.vector_store = vector_store
        self.rrf_k = rrf_k
        self.vector_weight = vector_weight

    def search_candidates(self, query: SearchQueryInput) -> list[HybridSearchCandidate]:
        filtered_docs = [
            doc
            for doc in self.keyword_repo.docs
            if self.keyword_repo._matches_filters(doc, query)
        ]
        if not filtered_docs:
            return []

        allowed_ids = {d.place_id for d in filtered_docs}
        terms = list(
            dict.fromkeys(
                _tokenize(query.raw_query)
                + [k.lower() for k in query.expanded_keywords]
                + [p.lower() for p in query.purpose_tags]
            )
        )

        # 1) 키워드 랭킹
        kw_scored: list[tuple[str, float]] = []
        for doc in filtered_docs:
            sc = self.keyword_repo._score_place(doc, terms)
            if sc > 0:
                kw_scored.append((doc.place_id, sc))
        kw_scored.sort(key=lambda x: x[1], reverse=True)
        kw_rank = {pid: rank for rank, (pid, _) in enumerate(kw_scored, start=1)}
        kw_score_map = dict(kw_scored)

        # 2) Vector 의미 랭킹
        semantic_query = " ".join(
            [query.raw_query] + query.expanded_keywords + query.purpose_tags
        ).strip()
        vec_scored = self.vector_store.search_similar(
            semantic_query,
            allowed_ids=allowed_ids,
            top_k=max(query.top_k_places * 3, 30),
        )
        vec_rank = {pid: rank for rank, (pid, _) in enumerate(vec_scored, start=1)}
        vec_score_map = dict(vec_scored)

        # 3) RRF 결합
        all_ids = set(kw_rank) | set(vec_rank)
        rrf_scores: dict[str, float] = {}
        for pid in all_ids:
            score = 0.0
            if pid in kw_rank:
                score += 1.0 / (self.rrf_k + kw_rank[pid])
            if pid in vec_rank:
                score += self.vector_weight / (self.rrf_k + vec_rank[pid])
            rrf_scores[pid] = score

        top_ids = sorted(rrf_scores, key=lambda pid: rrf_scores[pid], reverse=True)[
            : query.top_k_places
        ]

        candidates: list[HybridSearchCandidate] = []
        for pid in top_ids:
            doc = self.keyword_repo.docs_by_id[pid]
            evidences = self.keyword_repo.search_evidence_reviews(pid, query)
            candidates.append(
                HybridSearchCandidate(
                    place=doc,
                    stage1_rrf_score=round(rrf_scores[pid], 5),
                    keyword_score=round(kw_score_map.get(pid, 0.0), 3),
                    vector_score=round(vec_score_map.get(pid, 0.0), 4),
                    evidence_reviews=evidences,
                )
            )
        return candidates

    def search_and_build_context(
        self,
        query: SearchQueryInput,
        max_cards: int = DEFAULT_CONTEXT_K,
        max_context_chars: int = DEFAULT_CONTEXT_CHARS,
    ) -> tuple[list[HybridSearchCandidate], SearchContextPayload]:
        candidates = self.search_candidates(query)
        cards: list[PlaceContextCard] = []

        for cand in candidates[:max_cards]:
            doc = cand.place
            price_str = (
                f"대표메뉴 기준 약 {doc.median_price:,}원 (전체 메뉴 최저 {doc.min_price:,}원)"
                if doc.median_price is not None and doc.min_price is not None
                else "가격 정보 미제공"
            )
            menu_str = (
                ", ".join(
                    f"{m.menu_name}({m.price_int:,}원)" if m.price_int else m.menu_name
                    for m in doc.representative_menus[:4]
                )
                if doc.representative_menus
                else "메뉴 정보 미제공"
            )
            metrics_str = (
                f"유효리뷰 {doc.non_empty_review_count}건, "
                f"포토비율 {doc.photo_ratio:.0%}, "
                f"최근방문 {doc.latest_visit_date or '미상'} "
                f"(의미유사도 {cand.vector_score:.2f})"
            )
            quotes = [
                f"[{ev.visit_date or '날짜미상'}] {ev.review_text}"
                for ev in cand.evidence_reviews
            ]
            cards.append(
                PlaceContextCard(
                    place_id=doc.place_id,
                    place_name=doc.place_name,
                    category=doc.category,
                    location_hint=doc.address or doc.dong or "신촌·홍대 상권",
                    price_summary=price_str,
                    menu_summary=menu_str,
                    review_metrics=metrics_str,
                    evidence_quotes=quotes,
                )
            )

        payload = SearchContextPayload(
            query=query.raw_query,
            cards=cards,
            max_context_chars=max_context_chars,
        )
        return candidates, payload
