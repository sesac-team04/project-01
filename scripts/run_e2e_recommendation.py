"""E2E 추천 파이프라인 실행 스크립트.

전처리(MvpQueryInterpreter)
 -> 문장 단위 듀얼 Retriever(DualPgVectorRetriever)
 -> 부모 리뷰 원문 보강(Parent Document)
 -> LLM 최종 추천(LLMRestaurantRecommender, Structured Output)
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

    # 2. 문장 단위 듀얼 Retriever (최대 8건)
    retriever = DualPgVectorRetriever(connection_factory=engine.raw_connection)
    retrieval = retriever.retrieve(
        interpreted,
        mode="sentence",
        primary_top_k=args.primary_top_k,
        purpose_top_k=args.purpose_top_k,
        max_total=args.primary_top_k + args.purpose_top_k,
        max_per_restaurant=args.max_per_restaurant,
    )

    # 3. Parent Document: naver.reviews 원문 보강
    parent_texts = fetch_parent_review_texts(
        engine.raw_connection,
        [hit.review_id for hit in retrieval.merged_hits],
    )
    evidences = build_parent_document_evidences(retrieval.merged_hits, parent_texts)

    # 4. LLM 최종 추천 (gpt-4o-mini Structured Output)
    recommender = LLMRestaurantRecommender()
    recommendation = recommender.recommend(interpreted["raw_query"], evidences)

    print("=== RETRIEVED CANDIDATES (PARENT DOCUMENT, N=" + str(len(evidences)) + ") ===")
    for idx, ev in enumerate(evidences, start=1):
        print(
            f"  [{idx}] {ev.restaurant_name} ({ev.restaurant_id}) | "
            f"review_id={ev.review_id} | sim={ev.similarity:.4f} | by={ev.matched_by}"
        )
        print(f"      매칭 문장: {ev.matched_sentence}")

    print("\n=== FINAL RECOMMENDATION JSON ===")
    print(json.dumps(recommendation.model_dump(), ensure_ascii=False, indent=2))

    print("\n=== CITED EVIDENCE REVIEWS ===")
    ev_by_review = {ev.review_id: ev for ev in evidences}
    for rid in recommendation.evidence_review_ids:
        ev = ev_by_review.get(rid)
        if ev:
            print(f"  - review_id: {rid}")
            print(f"    매칭 문장: {ev.matched_sentence}")
            print(f"    리뷰 원문: {ev.parent_review_text}")


if __name__ == "__main__":
    main()
