"""E2E 추천 파이프라인 실행 스크립트 (docs/api-spec.md 4단계 규격).

전처리(MvpQueryInterpreter)
 -> 듀얼 Retriever(DualPgVectorRetriever: review / sentence)
 -> 부모 리뷰 원문 + 후보 매장 메뉴·가격 보강(Parent Document + naver.menus)
 -> LLM 최종 추천(LLMRestaurantRecommender: place_id, reason, evidence[{review_key, quote}] 또는 null)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.dual_retriever import DualPgVectorRetriever
from app.rag.query.mvp import MvpQueryInterpreter
from app.rag.recommender import (
    LLMRestaurantRecommender,
    build_parent_document_evidences,
    fetch_parent_review_texts,
    fetch_place_menus,
    fetch_place_review_counts,
)
from data.sql.db import get_engine

DEFAULT_QUERY = "신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용"


def _load_menu_names(engine) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT DISTINCT menu_name FROM naver.menus WHERE menu_name IS NOT NULL")
        ).all()
    return [row[0] for row in rows if row[0] and row[0].strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="E2E 음식점 추천 실행")
    parser.add_argument("--query", type=str, default=DEFAULT_QUERY)
    parser.add_argument("--mode", type=str, choices=("review", "sentence"), default="review")
    parser.add_argument("--primary-top-k", type=int, default=5)
    parser.add_argument("--purpose-top-k", type=int, default=3)
    parser.add_argument("--max-per-restaurant", type=int, default=2)
    args = parser.parse_args()

    load_dotenv(_PROJECT_ROOT / ".env")
    engine = get_engine()

    # 1. 전처리
    menu_names = _load_menu_names(engine)
    interpreter = MvpQueryInterpreter(menu_names)
    interpreted = interpreter.interpret_query(args.query)

    # 2. 듀얼 Retriever (최대 8건)
    retriever = DualPgVectorRetriever(connection_factory=engine.raw_connection)
    retrieval = retriever.retrieve(
        interpreted,
        mode=args.mode,
        primary_top_k=args.primary_top_k,
        purpose_top_k=args.purpose_top_k,
        max_total=args.primary_top_k + args.purpose_top_k,
        max_per_restaurant=args.max_per_restaurant,
    )

    # 3. Parent Document: naver.reviews 원문 + naver.menus 메뉴·가격 + 리뷰 수 보강
    parent_texts = fetch_parent_review_texts(
        engine.raw_connection,
        [hit.review_id for hit in retrieval.merged_hits],
    )
    menus_by_place = fetch_place_menus(
        engine.raw_connection,
        [hit.restaurant_id for hit in retrieval.merged_hits],
    )
    review_counts_by_place = fetch_place_review_counts(
        engine.raw_connection,
        [hit.restaurant_id for hit in retrieval.merged_hits],
    )
    evidences = build_parent_document_evidences(retrieval.merged_hits, parent_texts)

    # 4. LLM 최종 추천 (gpt-4o-mini Structured Output -> place_id, reason, evidence 또는 None)
    recommender = LLMRestaurantRecommender()
    recommendation = recommender.recommend(
        interpreted["raw_query"],
        evidences,
        menus_by_place=menus_by_place,
        review_counts_by_place=review_counts_by_place,
    )

    print(
        f"=== RETRIEVED CANDIDATES (MODE={args.mode.upper()}, "
        f"PARENT DOCUMENT, N={len(evidences)}) ==="
    )
    for idx, ev in enumerate(evidences, start=1):
        print(
            f"  [{idx}] {ev.restaurant_name} ({ev.restaurant_id}) | "
            f"review_key={ev.review_id} | sim={ev.similarity:.4f} | by={ev.matched_by}"
        )
        print(f"      매칭 문장: {ev.matched_sentence}")

    print("\n=== FINAL RECOMMENDATION JSON (docs/api-spec.md 4단계) ===")
    if recommendation is None:
        print("null")
    else:
        print(json.dumps(recommendation.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
