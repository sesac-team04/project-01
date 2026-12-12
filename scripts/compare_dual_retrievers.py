"""전처리(MvpQueryInterpreter) -> 듀얼 쿼리 Retriever (리뷰 단위 vs 문장 단위) 비교 실행 스크립트."""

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

from app.rag.dual_retriever import DualPgVectorRetriever, DualRetrievalResult
from app.rag.query.mvp import MvpQueryInterpreter
from data.sql.db import get_engine

DEFAULT_QUERY = "신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용"


def _load_menu_names(engine) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT DISTINCT menu_name FROM naver.menus WHERE menu_name IS NOT NULL")
        ).all()
    return [row[0] for row in rows if row[0] and row[0].strip()]


def _print_result(result: DualRetrievalResult) -> None:
    print(f"\n==================== MODE: {result.mode.upper()} ====================")
    print(f"primary_query: {result.primary_query}")
    print(f"purpose_query: {result.purpose_query}")
    print(
        f"counts: primary_hits={len(result.primary_hits)}, "
        f"purpose_hits={len(result.purpose_hits)}, "
        f"merged_hits={len(result.merged_hits)}, "
        f"unique_restaurants={len({h.restaurant_id for h in result.merged_hits})}"
    )

    # 필수 4개 필드 검증
    all_fields_ok = all(
        bool(h.restaurant_id and h.id and h.text and h.review_id)
        for h in result.merged_hits
    )
    print(f"required 4 fields (restaurant_id, id, text, review_id) non-empty: {all_fields_ok}")

    for idx, hit in enumerate(result.merged_hits, start=1):
        preview = hit.text.replace("\n", " ")
        if len(preview) > 85:
            preview = preview[:82] + "..."
        print(
            f"  [{idx}] sim={hit.similarity:.4f} by={hit.matched_by} | "
            f"restaurant_id={hit.restaurant_id} ({hit.restaurant_name}) | "
            f"id={hit.id} | review_id={hit.review_id}"
        )
        print(f"      text: {preview}")


def main() -> None:
    parser = argparse.ArgumentParser(description="리뷰 단위 vs 문장 단위 듀얼 Retriever 비교")
    parser.add_argument("--query", type=str, default=DEFAULT_QUERY)
    parser.add_argument("--primary-top-k", type=int, default=5)
    parser.add_argument("--purpose-top-k", type=int, default=3)
    parser.add_argument("--max-per-restaurant", type=int, default=2)
    args = parser.parse_args()

    load_dotenv(_PROJECT_ROOT / ".env")
    engine = get_engine()

    menu_names = _load_menu_names(engine)
    interpreter = MvpQueryInterpreter(menu_names)
    interpreted = interpreter.interpret_query(args.query)

    print("=== MvpQueryInterpreter OUTPUT ===")
    summary = {
        "raw_query": interpreted["raw_query"],
        "filters": {
            "menus_count": len(interpreted["filters"]["menus"]),
            "menus_sample": interpreted["filters"]["menus"][:8],
            "price_min": interpreted["filters"]["price_min"],
            "price_max": interpreted["filters"]["price_max"],
        },
        "purpose": interpreted["purpose"],
        "semantic_query": interpreted["semantic_query"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    retriever = DualPgVectorRetriever(connection_factory=engine.raw_connection)

    for mode in ("review", "sentence"):
        res = retriever.retrieve(
            interpreted,
            mode=mode,
            primary_top_k=args.primary_top_k,
            purpose_top_k=args.purpose_top_k,
            max_total=args.primary_top_k + args.purpose_top_k,
            max_per_restaurant=args.max_per_restaurant,
        )
        _print_result(res)


if __name__ == "__main__":
    main()
