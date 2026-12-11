"""감성·신뢰도 가점·감점 모듈 (WBS 5.2, 5.4, 5.5).

- 재정렬 점수(또는 1차 검색 점수)에 문장 감성(긍정 가점, 부정 감점)과
  리뷰 신뢰도(신뢰도 주의 매장 감점)를 반영한다.

담당: 검색·RAG
참고 강의: 강의 외 (우리 추가)
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from app.rag.documents import HybridSearchCandidate


class PlaceSentimentSignal(BaseModel):
    """매장별 질문 속성 기준 문장 감성 집계 신호 (WBS 3.5 / 5.2 연동)."""

    place_id: str
    sentiment_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    positive_count: int = Field(default=0, ge=0)
    negative_count: int = Field(default=0, ge=0)


class PlaceTrustSignal(BaseModel):
    """매장별 리뷰 신뢰도 신호 (WBS 4.6 / 5.4 연동)."""

    place_id: str
    trust_score: float = Field(default=100.0, ge=0.0, le=100.0)
    is_caution: bool = False
    badge: str = "양호"


class ScoringWeights(BaseModel):
    """검색 최종 순위 산정 가중치 (WBS 5.5 튜닝 대상)."""

    rerank_weight: float = 0.65
    rrf_weight: float = 0.35
    sentiment_weight: float = 0.20
    caution_penalty: float = 0.25
    low_trust_weight: float = 0.10


class ScoredSearchCandidate(BaseModel):
    """감성·신뢰도 가감점이 반영된 최종 순위 후보."""

    candidate: HybridSearchCandidate
    base_score: float
    sentiment_delta: float
    trust_delta: float
    final_score: float
    reason_tags: list[str] = Field(default_factory=list)


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _normalize_rerank_score(score: float | None) -> float:
    if score is None:
        return 0.0
    if 0.0 <= score <= 1.0:
        return float(score)
    return _sigmoid(float(score))


def score_and_rank_candidates(
    candidates: Sequence[HybridSearchCandidate],
    *,
    sentiment_signals: Mapping[str, PlaceSentimentSignal] | None = None,
    trust_signals: Mapping[str, PlaceTrustSignal] | None = None,
    weights: ScoringWeights | None = None,
) -> list[ScoredSearchCandidate]:
    """재정렬/RRF 점수에 문장 감성과 매장 신뢰도를 반영해 재정렬합니다."""
    if not candidates:
        return []

    w = weights or ScoringWeights()
    sent_map = sentiment_signals or {}
    trust_map = trust_signals or {}

    max_rrf = max((c.stage1_rrf_score for c in candidates), default=0.0)
    scored: list[ScoredSearchCandidate] = []

    for cand in candidates:
        pid = cand.place.place_id
        rrf_norm = (cand.stage1_rrf_score / max_rrf) if max_rrf > 0 else 0.0
        rerank_norm = _normalize_rerank_score(cand.rerank_score)

        if cand.rerank_score is not None:
            base_score = (w.rerank_weight * rerank_norm) + (w.rrf_weight * rrf_norm)
        else:
            base_score = rrf_norm

        tags: list[str] = []
        sentiment_delta = 0.0
        sent = sent_map.get(pid)
        if sent is not None and sent.sentiment_score != 0.0:
            sentiment_delta = w.sentiment_weight * sent.sentiment_score
            if sentiment_delta > 0:
                tags.append("속성 감성 긍정 가점")
            else:
                tags.append("속성 감성 부정 감점")

        trust_delta = 0.0
        trust = trust_map.get(pid)
        if trust is not None:
            if trust.is_caution:
                trust_delta -= w.caution_penalty
                tags.append("신뢰도 주의 감점")
            elif trust.trust_score < 70.0:
                deficit = (70.0 - trust.trust_score) / 70.0
                trust_delta -= w.low_trust_weight * deficit
                tags.append("신뢰도 보통 이하 감점")

        final_score = base_score + sentiment_delta + trust_delta
        scored.append(
            ScoredSearchCandidate(
                candidate=cand,
                base_score=round(base_score, 6),
                sentiment_delta=round(sentiment_delta, 6),
                trust_delta=round(trust_delta, 6),
                final_score=round(final_score, 6),
                reason_tags=tags,
            )
        )

    scored.sort(key=lambda item: item.final_score, reverse=True)
    return scored
