"""Stage 2 RAG 파이프라인 단위 테스트 (WBS 5.2, 5.3, 5.4, 5.5, 5.6)."""

from __future__ import annotations

from app.rag.documents import EvidenceReview, HybridSearchCandidate, PlaceSearchDocument, SearchQueryInput
from app.rag.pipeline import build_stage2_runnable, extract_citations, run_stage2_pipeline
from app.rag.reranker import CrossEncoderReranker
from app.rag.scoring import PlaceSentimentSignal, PlaceTrustSignal, score_and_rank_candidates


class _FakeCrossEncoder:
    def __init__(self, score_by_keyword: dict[str, float]) -> None:
        self.score_by_keyword = score_by_keyword

    def predict(
        self,
        sentences: list[tuple[str, str]],
        *,
        batch_size: int = 16,
        show_progress_bar: bool = False,
    ) -> list[float]:
        scores: list[float] = []
        for _, doc in sentences:
            val = 0.1
            for kw, sc in self.score_by_keyword.items():
                if kw in doc:
                    val = sc
                    break
            scores.append(val)
        return scores


def _make_candidate(
    place_id: str,
    name: str,
    review_text: str,
    rrf: float = 0.03,
) -> HybridSearchCandidate:
    doc = PlaceSearchDocument(
        place_id=place_id,
        place_name=name,
        category="일식 > 라멘",
        summary_text=f"{name} 요약",
    )
    return HybridSearchCandidate(
        place=doc,
        stage1_rrf_score=rrf,
        evidence_reviews=[
            EvidenceReview(
                place_id=place_id,
                review_key=f"rk_{place_id}",
                review_text=review_text,
                normalized_text=review_text,
            )
        ],
    )


def test_cross_encoder_reranker_reorders_and_limits_top_k() -> None:
    c1 = _make_candidate("p1", "가게A", "평범한 식사였습니다.")
    c2 = _make_candidate("p2", "가게B", "국물이 진하고 조용해서 혼밥하기 좋아요.")
    c3 = _make_candidate("p3", "가게C", "웨이팅이 길어요.")

    reranker = CrossEncoderReranker(
        backend=_FakeCrossEncoder({"가게B": 0.95, "가게C": 0.40, "가게A": 0.20})
    )
    res = reranker.rerank("국물 진한 혼밥 라멘", [c1, c2, c3], candidate_limit=8, top_k=2)

    assert [c.place.place_id for c in res] == ["p2", "p3"]
    assert res[0].rerank_score == 0.95

    runnable_out = reranker.as_runnable(top_k=1).invoke({"query": "국물", "candidates": [c1, c2, c3]})
    assert [c.place.place_id for c in runnable_out["candidates"]] == ["p2"]


def test_scoring_applies_sentiment_and_trust_adjustments() -> None:
    c_good = _make_candidate("p_good", "좋은집", "친절하고 맛있어요.", rrf=0.03).model_copy(
        update={"rerank_score": 0.80}
    )
    c_caution = _make_candidate("p_caution", "주의집", "이벤트 리뷰가 많아요.", rrf=0.03).model_copy(
        update={"rerank_score": 0.85}
    )

    ranked = score_and_rank_candidates(
        [c_caution, c_good],
        sentiment_signals={
            "p_good": PlaceSentimentSignal(place_id="p_good", sentiment_score=0.8),
            "p_caution": PlaceSentimentSignal(place_id="p_caution", sentiment_score=-0.2),
        },
        trust_signals={
            "p_good": PlaceTrustSignal(place_id="p_good", trust_score=92.0, is_caution=False),
            "p_caution": PlaceTrustSignal(place_id="p_caution", trust_score=35.0, is_caution=True, badge="주의"),
        },
    )

    assert ranked[0].candidate.place.place_id == "p_good"
    assert ranked[0].sentiment_delta > 0
    assert ranked[1].trust_delta < 0
    assert "신뢰도 주의 감점" in ranked[1].reason_tags


def test_stage2_pipeline_returns_citations_with_offsets() -> None:
    c1 = _make_candidate("p1", "조용한라멘", "면이 탱글해요. 혼밥하기 조용하고 국물이 진해요.")
    c2 = _make_candidate("p2", "시끄러운집", "사람이 너무 많아서 시끄러워요.")
    query = SearchQueryInput(raw_query="조용하고 국물 진한 라멘", expanded_keywords=["혼밥"])

    reranker = CrossEncoderReranker(backend=_FakeCrossEncoder({"조용한라멘": 0.9, "시끄러운집": 0.2}))
    results = run_stage2_pipeline(query, [c2, c1], reranker=reranker, top_k=2)

    assert results[0].scored.candidate.place.place_id == "p1"
    cits = results[0].citations
    assert len(cits) >= 1
    assert "혼밥하기 조용하고 국물이 진해요." in cits[0].sentence_text
    assert cits[0].char_start is not None and cits[0].char_end is not None
    assert set(cits[0].matched_terms) >= {"혼밥", "국물"}

    runnable = build_stage2_runnable(reranker=reranker, top_k=1)
    chained = runnable.invoke({"query": query, "candidates": [c2, c1]})
    assert len(chained) == 1
    assert chained[0].scored.candidate.place.place_id == "p1"
