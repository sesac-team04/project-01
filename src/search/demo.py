"""Interactive CLI demo for testing local restaurant hybrid search."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.search.csv_repository import (
    InMemoryHybridSearchRepository,
    LocalCsvPlaceSourceRepository,
    build_place_documents_and_reviews,
)
from src.search.schemas import SearchQueryInput
from src.search.vector_store import HybridPlaceSearchEngine, OpenAIPlaceVectorStore


def _build_engine(
    data_dir: str | Path | None = None,
) -> HybridPlaceSearchEngine | InMemoryHybridSearchRepository:
    load_dotenv(_PROJECT_ROOT / ".env")
    target_dir = Path(data_dir) if data_dir is not None else (_PROJECT_ROOT / "outputs" / "data")
    print(f"데이터를 불러오는 중입니다... ({target_dir})")
    repo = LocalCsvPlaceSourceRepository(target_dir)
    docs, reviews_by_place = build_place_documents_and_reviews(repo)
    kw_repo = InMemoryHybridSearchRepository(docs, reviews_by_place)

    if os.getenv("OPENAI_API_KEY", "").strip():
        vec_store = OpenAIPlaceVectorStore()
        reused, built = vec_store.load_or_build(docs)
        print(
            f"준비 완료! 총 {len(docs)}개 매장 로드됨 "
            f"(AI 의미검색 활성화: 캐시 {reused}건 / 신규 임베딩 {built}건)\n"
        )
        return HybridPlaceSearchEngine(kw_repo, vec_store)

    print(f"준비 완료! 총 {len(docs)}개 매장 로드됨 (OPENAI_API_KEY 미설정: 키워드 검색 모드)\n")
    return kw_repo


def _run_query(
    engine: HybridPlaceSearchEngine | InMemoryHybridSearchRepository,
    raw_query: str,
) -> None:
    query = SearchQueryInput(raw_query=raw_query)
    _, payload = engine.search_and_build_context(query)
    print("\n" + "=" * 60)
    if not payload.cards:
        print("조건에 맞는 매장을 찾지 못했습니다.")
    else:
        print(payload.render_context_text())
    print("=" * 60 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="신촌·홍대 맛집 로컬 검색 데모")
    parser.add_argument("--query", "-q", type=str, default=None, help="단발성 검색 질의")
    args = parser.parse_args()

    engine = _build_engine()

    if args.query:
        _run_query(engine, args.query)
        return

    print("찾고 싶은 맛집 조건을 입력하세요. (종료: exit 또는 q)")
    print("예시) 신촌 혼밥 라멘 / 홍대 분위기 좋은 파스타 / 가성비 돈까스\n")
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
        _run_query(engine, text)


if __name__ == "__main__":
    sys.exit(main())
