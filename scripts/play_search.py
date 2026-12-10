"""터미널에서 실제 신촌·홍대 식당 데이터를 검색하고 근거 문장을 바로 확인하는 대화형 스크립트."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.csv_repository import (
    InMemoryHybridSearchRepository,
    LocalCsvPlaceSourceRepository,
    build_place_documents_and_reviews,
)
from app.rag.documents import SearchQueryInput
from app.rag.pipeline import run_stage2_pipeline
from app.rag.retriever import HybridPlaceSearchEngine, OpenAIPlaceVectorStore


def _build_engine() -> HybridPlaceSearchEngine | InMemoryHybridSearchRepository:
    load_dotenv(_PROJECT_ROOT / ".env")
    data_dir = _PROJECT_ROOT / "data" / "csv"
    print(f"식당/리뷰 데이터를 불러오는 중입니다... ({data_dir})")
    repo = LocalCsvPlaceSourceRepository(data_dir)
    docs, reviews_by_place = build_place_documents_and_reviews(repo)
    kw_repo = InMemoryHybridSearchRepository(docs, reviews_by_place)

    if os.getenv("OPENAI_API_KEY", "").strip():
        vec_store = OpenAIPlaceVectorStore()
        reused, built = vec_store.load_or_build(docs)
        print(f"준비 완료! 총 {len(docs)}개 매장 로드됨 (의미검색 캐시 {reused}건 / 신규 {built}건)\n")
        return HybridPlaceSearchEngine(kw_repo, vec_store)

    print(f"준비 완료! 총 {len(docs)}개 매장 로드됨 (키워드 검색 모드)\n")
    return kw_repo


def _run_once(
    engine: HybridPlaceSearchEngine | InMemoryHybridSearchRepository,
    raw_query: str,
) -> None:
    query = SearchQueryInput(raw_query=raw_query, top_k_places=8)
    candidates = engine.search_candidates(query)
    if not candidates:
        print("\n조건에 맞는 매장을 찾지 못했습니다.\n")
        return

    ranked = run_stage2_pipeline(query, candidates, top_k=3)
    print("\n" + "=" * 64)
    print(f"[질문] {raw_query}")
    print("=" * 64)
    for i, item in enumerate(ranked, 1):
        sc = item.scored
        doc = sc.candidate.place
        price_txt = f"대표 {doc.median_price:,}원" if doc.median_price else "가격 미상"
        loc_txt = doc.address or doc.dong or "신촌·홍대"
        print(f"\n{i}위. {doc.place_name} ({doc.category or '음식점'})")
        print(f"    가격: {price_txt} | 위치: {loc_txt} | 점수: {sc.final_score:.4f}")
        if item.citations:
            for cit in item.citations[:2]:
                print(f"    └ 근거 [{cit.char_start}-{cit.char_end}]: \"{cit.sentence_text}\"")
        else:
            print("    └ 일치하는 근거 문장 없음")
    print("\n" + "=" * 64 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="실제 식당 데이터 대화형 검색 테스트")
    parser.add_argument("-q", "--query", type=str, default=None, help="단발성 검색 질문")
    args = parser.parse_args()

    engine = _build_engine()
    if args.query:
        _run_once(engine, args.query)
        return

    print("찾고 싶은 맛집을 자유롭게 입력해 보세요! (종료: q)")
    print("예시) 조용하고 국물 진한 라멘 / 가성비 돈가스 / 데이트 파스타\n")
    while True:
        try:
            text = input("질문> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n종료합니다.")
            break
        if not text:
            continue
        if text.lower() in {"q", "quit", "exit"}:
            print("종료합니다.")
            break
        _run_once(engine, text)


if __name__ == "__main__":
    main()
