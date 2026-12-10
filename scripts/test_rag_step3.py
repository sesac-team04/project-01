"""터미널에서 3단계(재정렬 + 감성/신뢰도 점수 반영 + 근거 문장)를 바로 확인하는 스크립트."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.documents import EvidenceReview, HybridSearchCandidate, PlaceSearchDocument, SearchQueryInput
from app.rag.pipeline import run_stage2_pipeline
from app.rag.reranker import CrossEncoderReranker
from app.rag.scoring import PlaceSentimentSignal, PlaceTrustSignal


def _sample_candidates() -> list[HybridSearchCandidate]:
    samples = [
        (
            "p1",
            "부탄츄 신촌점",
            "일식 > 일본식라면",
            0.032,
            "rk1",
            "면 굵기도 고를 수 있고 마늘 숙주 파 양도 조절할 수 있어요. 국물이 진하고 맛있습니다.",
        ),
        (
            "p2",
            "홍보의심 라멘",
            "일식 > 일본식라면",
            0.035,
            "rk2",
            "리뷰 이벤트로 음료수 받았습니다. 국물은 보통이에요.",
        ),
        (
            "p3",
            "조용한 혼밥집",
            "일식 > 일본식라면",
            0.029,
            "rk3",
            "혼밥하기 조용하고 분위기가 차분해요. 국물이 진해서 자주 옵니다.",
        ),
    ]
    return [
        HybridSearchCandidate(
            place=PlaceSearchDocument(
                place_id=pid,
                place_name=name,
                category=cat,
                summary_text=text,
            ),
            stage1_rrf_score=rrf,
            evidence_reviews=[
                EvidenceReview(
                    place_id=pid,
                    review_key=rk,
                    review_text=text,
                    normalized_text=text,
                )
            ],
        )
        for pid, name, cat, rrf, rk, text in samples
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="3단계(재정렬·감성/신뢰도 점수) 터미널 확인")
    parser.add_argument("--query", default="조용하고 국물 진한 라멘집")
    parser.add_argument("--real-reranker", action="store_true", help="실제 bge-reranker-v2-m3 모델 사용")
    args = parser.parse_args()

    candidates = _sample_candidates()
    print(f"\n[질문] {args.query}")
    print("\n--- 1차 검색 순위 (점수 반영 전) ---")
    for i, c in enumerate(candidates, 1):
        print(f"  {i}위 | {c.place.place_name} (1차 점수: {c.stage1_rrf_score})")

    reranker = CrossEncoderReranker() if args.real_reranker else None
    sentiment_signals = {
        "p1": PlaceSentimentSignal(place_id="p1", sentiment_score=0.7),
        "p2": PlaceSentimentSignal(place_id="p2", sentiment_score=0.0),
        "p3": PlaceSentimentSignal(place_id="p3", sentiment_score=0.9),
    }
    trust_signals = {
        "p1": PlaceTrustSignal(place_id="p1", trust_score=90.0, is_caution=False, badge="양호"),
        "p2": PlaceTrustSignal(place_id="p2", trust_score=32.0, is_caution=True, badge="주의"),
        "p3": PlaceTrustSignal(place_id="p3", trust_score=95.0, is_caution=False, badge="양호"),
    }

    results = run_stage2_pipeline(
        SearchQueryInput(raw_query=args.query, expanded_keywords=["혼밥"]),
        candidates,
        reranker=reranker,
        sentiment_signals=sentiment_signals,
        trust_signals=trust_signals,
        top_k=3,
    )

    print("\n--- 3단계 최종 순위 (감성 가점 + 홍보의심 감점 반영 후) ---")
    for i, item in enumerate(results, 1):
        sc = item.scored
        tags = ", ".join(sc.reason_tags) if sc.reason_tags else "변동 없음"
        print(
            f"  {i}위 | {sc.candidate.place.place_name} "
            f"(최종: {sc.final_score:.4f} = 기본 {sc.base_score:.3f} "
            f"+ 감성 {sc.sentiment_delta:+.3f} + 신뢰도 {sc.trust_delta:+.3f} | {tags})"
        )
        for cit in item.citations[:1]:
            print(f"       └ 근거문장 [{cit.char_start}-{cit.char_end}]: \"{cit.sentence_text}\"")


if __name__ == "__main__":
    main()
