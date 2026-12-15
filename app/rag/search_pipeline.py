"""검색·RAG 통합 진입점 (YIJ-38, docs/api-spec.md 검색 내부 흐름 1 - 4단계).

질문 원문(str) -> 전처리(MvpQueryInterpreter)
 -> 듀얼 벡터 검색(DualPgVectorRetriever, 기본 mode="review")
 -> 부모 리뷰 원문·후보 매장 메뉴·가격 보강(naver.reviews, naver.menus)
 -> LLM 최종 추천(LLMRestaurantRecommender: RecommendationOutput | None)

메뉴 사전·전처리기·Retriever·Recommender를 1회 초기화 후 재사용하므로
FastAPI 서비스 레이어 또는 Lifespan에 바로 연결할 수 있습니다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.rag.dual_retriever import DualPgVectorRetriever
from app.rag.query.mvp import MvpQueryInterpreter
from app.rag.recommender import (
    LLMRestaurantRecommender,
    RecommendationOutput,
    build_parent_document_evidences,
    fetch_parent_review_texts,
    fetch_place_menus,
    fetch_place_review_counts,
)

RetrievalMode = Literal["review", "sentence"]
DEFAULT_RETRIEVAL_MODE: RetrievalMode = "review"


def load_distinct_menu_names(engine: Engine) -> list[str]:
    """naver.menus에서 중복 없는 메뉴명 목록을 조회합니다."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT DISTINCT menu_name FROM naver.menus WHERE menu_name IS NOT NULL")
        ).all()
    return [str(row[0]).strip() for row in rows if row[0] and str(row[0]).strip()]


class SearchRecommendationPipeline:
    """전처리 -> pgvector 검색 -> 원문·메뉴 보강 -> LLM 추천 통합 파이프라인."""

    def __init__(
        self,
        *,
        engine: Engine | None = None,
        connection_factory: Callable[[], Any] | None = None,
        menu_names: Sequence[str] | None = None,
        interpreter: MvpQueryInterpreter | None = None,
        retriever: DualPgVectorRetriever | None = None,
        recommender: LLMRestaurantRecommender | None = None,
        mode: RetrievalMode = DEFAULT_RETRIEVAL_MODE,
        primary_top_k: int = 5,
        purpose_top_k: int = 3,
        max_per_restaurant: int = 2,
    ) -> None:
        if engine is None and connection_factory is None and retriever is None:
            from data.sql.db import get_engine

            engine = get_engine()

        self._engine = engine
        self._connection_factory = connection_factory or (
            engine.raw_connection if engine is not None else None
        )
        self.mode: RetrievalMode = mode
        self.primary_top_k = primary_top_k
        self.purpose_top_k = purpose_top_k
        self.max_per_restaurant = max_per_restaurant

        if interpreter is not None:
            self._interpreter = interpreter
        else:
            if menu_names is None:
                if engine is None:
                    raise ValueError("interpreter, menu_names, engine 중 하나는 필수입니다.")
                menu_names = load_distinct_menu_names(engine)
            self._interpreter = MvpQueryInterpreter(list(menu_names))

        if retriever is not None:
            self._retriever = retriever
        else:
            if self._connection_factory is None:
                raise ValueError("retriever 또는 connection_factory/engine이 필요합니다.")
            self._retriever = DualPgVectorRetriever(
                connection_factory=self._connection_factory
            )

        self._recommender = recommender or LLMRestaurantRecommender()

    def search_and_recommend(
        self,
        query: str,
        *,
        mode: RetrievalMode | None = None,
    ) -> RecommendationOutput | None:
        """자연어 질문으로 1위 추천 매장·이유·원문 근거를 반환합니다. 근거 부족 시 None."""
        cleaned = query.strip()
        if not cleaned:
            return None

        # 1. 질문 해석 (YIJ-37)
        interpreted = self._interpreter.interpret_query(cleaned)

        # 2. SQL 1차 필터 + 듀얼 벡터 의미 검색 (YIJ-38)
        active_mode = mode or self.mode
        retrieval = self._retriever.retrieve(
            interpreted,
            mode=active_mode,
            primary_top_k=self.primary_top_k,
            purpose_top_k=self.purpose_top_k,
            max_total=self.primary_top_k + self.purpose_top_k,
            max_per_restaurant=self.max_per_restaurant,
        )
        if not retrieval.merged_hits:
            return None

        # 3. 부모 리뷰 원문 + 후보 매장 메뉴·가격 + 리뷰 수 보강
        review_ids = [hit.review_id for hit in retrieval.merged_hits]
        place_ids = [hit.restaurant_id for hit in retrieval.merged_hits]

        if self._connection_factory is not None:
            parent_texts = fetch_parent_review_texts(self._connection_factory, review_ids)
            menus_by_place = fetch_place_menus(self._connection_factory, place_ids)
            review_counts_by_place = fetch_place_review_counts(
                self._connection_factory, place_ids
            )
        else:
            parent_texts = {hit.review_id: hit.text for hit in retrieval.merged_hits}
            menus_by_place = {}
            review_counts_by_place = {}

        evidences = build_parent_document_evidences(retrieval.merged_hits, parent_texts)

        # 4. LLM 최종 1곳 선정 + 원문 quote 검증 (근거 없으면 None)
        return self._recommender.recommend(
            interpreted["raw_query"],
            evidences,
            menus_by_place=menus_by_place,
            review_counts_by_place=review_counts_by_place,
        )
