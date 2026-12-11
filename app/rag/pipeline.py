"""검색 파이프라인 연결 모듈 (WBS 5.3, 5.5, 5.6).

query/ 전처리 -> retriever 검색 -> reranker 재정렬 -> scoring 가감점 -> 근거 문장 하이라이트(citation).

담당: 검색·RAG
참고 강의: Day27 app/pipeline.py, Day31 app/rag/pipeline.py
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, Field

from app.rag.documents import HybridSearchCandidate, SearchQueryInput
from app.rag.reranker import CrossEncoderReranker
from app.rag.scoring import (
    PlaceSentimentSignal,
    PlaceTrustSignal,
    ScoredSearchCandidate,
    ScoringWeights,
    score_and_rank_candidates,
)
from app.rag.sentences import split_review_sentences

_TOKEN_RE = re.compile(r"[가-힣a-zA-Z0-9]{2,}")


class CitationHighlight(BaseModel):
    """검색 결과 화면 하이라이트용 근거 문장 위치 정보 (WBS 5.6)."""

    place_id: str
    review_key: str
    sentence_idx: int
    sentence_text: str
    char_start: int | None = None
    char_end: int | None = None
    matched_terms: list[str] = Field(default_factory=list)


class RankedSearchItem(BaseModel):
    """파이프라인 최종 반환 단위 (순위 점수 + 근거 문장 하이라이트 포함)."""

    scored: ScoredSearchCandidate
    citations: list[CitationHighlight] = Field(default_factory=list)


def extract_citations(
    query: SearchQueryInput,
    candidate: HybridSearchCandidate,
    *,
    max_citations: int = 3,
) -> list[CitationHighlight]:
    """매장 근거 리뷰에서 질의 키워드와 일치하는 문장 및 원문 위치를 추출합니다."""
    terms = list(
        dict.fromkeys(
            _TOKEN_RE.findall(query.raw_query.lower())
            + [k.lower() for k in query.expanded_keywords if len(k.strip()) >= 2]
            + [p.lower() for p in query.purpose_tags if len(p.strip()) >= 2]
        )
    )

    scored_sentences: list[tuple[int, int, CitationHighlight]] = []
    for ev_order, ev in enumerate(candidate.evidence_reviews):
        if not ev.review_text:
            continue
        sentences = split_review_sentences(
            ev.review_text,
            review_key=ev.review_key,
            place_id=candidate.place.place_id,
        )
        for sent in sentences:
            lowered = sent.sentence_text.lower()
            matched = [t for t in terms if t in lowered]
            # 키워드 매치가 없더라도 첫 번째 근거 리뷰의 첫 문장은 기본 후보로 유지
            score = len(matched) * 10 + (1 if ev_order == 0 and sent.sentence_idx == 1 else 0)
            if score <= 0:
                continue
            scored_sentences.append(
                (
                    score,
                    -ev_order,
                    CitationHighlight(
                        place_id=candidate.place.place_id,
                        review_key=sent.review_key,
                        sentence_idx=sent.sentence_idx,
                        sentence_text=sent.sentence_text,
                        char_start=sent.char_start,
                        char_end=sent.char_end,
                        matched_terms=matched,
                    ),
                )
            )

    scored_sentences.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored_sentences[:max_citations]]


def run_stage2_pipeline(
    query: SearchQueryInput,
    candidates: Sequence[HybridSearchCandidate],
    *,
    reranker: CrossEncoderReranker | None = None,
    sentiment_signals: Mapping[str, PlaceSentimentSignal] | None = None,
    trust_signals: Mapping[str, PlaceTrustSignal] | None = None,
    weights: ScoringWeights | None = None,
    rerank_pool_size: int = 8,
    top_k: int = 3,
    max_citations: int = 3,
) -> list[RankedSearchItem]:
    """1차 검색 후보에 재정렬·감성/신뢰도 가감점·근거 문장 하이라이트를 순서대로 적용합니다."""
    if not candidates or top_k <= 0:
        return []

    working = (
        reranker.rerank(
            query.raw_query,
            candidates,
            candidate_limit=rerank_pool_size,
            top_k=min(rerank_pool_size, len(candidates)),
        )
        if reranker is not None
        else list(candidates)
    )

    ranked = score_and_rank_candidates(
        working,
        sentiment_signals=sentiment_signals,
        trust_signals=trust_signals,
        weights=weights,
    )[:top_k]

    return [
        RankedSearchItem(
            scored=item,
            citations=extract_citations(query, item.candidate, max_citations=max_citations),
        )
        for item in ranked
    ]


def build_stage2_runnable(
    *,
    reranker: CrossEncoderReranker | None = None,
    weights: ScoringWeights | None = None,
    rerank_pool_size: int = 8,
    top_k: int = 3,
) -> RunnableLambda[dict[str, Any], list[RankedSearchItem]]:
    """LangChain Runnable 체인에 바로 연결할 수 있는 Stage 2 파이프라인 래퍼."""

    def _invoke(payload: dict[str, Any]) -> list[RankedSearchItem]:
        return run_stage2_pipeline(
            payload["query"],
            payload.get("candidates", []),
            reranker=reranker,
            sentiment_signals=payload.get("sentiment_signals"),
            trust_signals=payload.get("trust_signals"),
            weights=payload.get("weights", weights),
            rerank_pool_size=int(payload.get("rerank_pool_size", rerank_pool_size)),
            top_k=int(payload.get("top_k", top_k)),
        )

    return RunnableLambda(_invoke)
