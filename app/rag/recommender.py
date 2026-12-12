"""Parent Document 방식(문장 단위 검색 + 리뷰 원문 보강) LLM 추천기.

- 문장 단위 Retriever 결과(최대 8건)에 naver.reviews의 리뷰 원문을 붙여 컨텍스트를 구성합니다.
- 모델명은 환경변수(LLM_MODEL -> OPENAI_MODEL -> gpt-4o-mini)에서 읽습니다.
- Structured Outputs(Pydantic)로 restaurant_id, reason, evidence_review_ids를 강제하고,
  컨텍스트에 없는 ID 반환(Hallucination)을 후검증으로 차단합니다.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field

from app.rag.dual_retriever import RetrievedEvidence

DEFAULT_LLM_MODEL = "gpt-4o-mini"

SYSTEM_PROMPT = """당신은 신촌 지역 음식점 추천 전문가입니다.
사용자의 원본 질문(raw_query)과 검색된 후보 음식점 리뷰 컨텍스트(최대 8건)를 비교해,
사용자 조건에 가장 적합한 단 1개의 음식점을 선정하고 근거와 함께 추천하세요.

반드시 지켜야 할 규칙:
1. 제공된 후보 목록에 있는 restaurant_id와 review_id만 사용하세요. 절대 ID를 지어내지 마세요.
2. 매칭 문장뿐 아니라 리뷰 원문 전체 맥락을 확인하세요. (예: 초밥집을 찾는데 실제로는 방어/술집 위주인 곳보다 초밥과 분위기 조건이 함께 맞는 곳을 우선)
3. evidence_review_ids에는 최종 선택한 restaurant_id에 속한 review_id만 1개 이상 포함하세요.
4. reason은 한국어로 2-4문장 이내로, 사용자 질문의 핵심 조건(메뉴·가격·분위기·목적)과 리뷰 근거를 연결해 구체적으로 작성하세요.
"""


class ParentDocumentEvidence(BaseModel):
    """문장 단위 검색 결과에 부모 리뷰 원문을 결합한 LLM 컨텍스트 단위."""

    restaurant_id: str
    restaurant_name: str = ""
    id: str
    review_id: str
    matched_sentence: str
    parent_review_text: str
    similarity: float
    matched_by: list[str] = Field(default_factory=list)


class RecommendationOutput(BaseModel):
    """LLM 최종 추천 응답 스키마."""

    restaurant_id: str = Field(..., min_length=1)
    restaurant_name: str = Field(default="")
    reason: str = Field(..., min_length=1)
    evidence_review_ids: list[str] = Field(..., min_length=1)


def fetch_parent_review_texts(
    connection_factory: Callable[[], Any],
    review_ids: Sequence[str],
) -> dict[str, str]:
    """review_key 목록에 대응하는 naver.reviews.review_text 원문을 배치 조회합니다."""
    unique_ids = list(dict.fromkeys(rid for rid in review_ids if rid))
    if not unique_ids:
        return {}

    sql = """
        SELECT review_key, COALESCE(review_text, '')
        FROM naver.reviews
        WHERE review_key = ANY(%s)
    """.strip()

    with connection_factory() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (unique_ids,))
            rows = cur.fetchall()

    return {str(row[0]): str(row[1]) for row in rows}


def build_parent_document_evidences(
    hits: Sequence[RetrievedEvidence],
    parent_texts: Mapping[str, str],
    *,
    max_review_chars: int = 400,
) -> list[ParentDocumentEvidence]:
    """문장 단위 히트에 부모 리뷰 원문을 결합합니다."""
    results: list[ParentDocumentEvidence] = []
    for hit in hits:
        raw_parent = (parent_texts.get(hit.review_id) or hit.text).strip()
        normalized_parent = " ".join(raw_parent.split())
        if len(normalized_parent) > max_review_chars:
            normalized_parent = normalized_parent[: max_review_chars - 3].rstrip() + "..."
        results.append(
            ParentDocumentEvidence(
                restaurant_id=hit.restaurant_id,
                restaurant_name=hit.restaurant_name,
                id=hit.id,
                review_id=hit.review_id,
                matched_sentence=hit.text,
                parent_review_text=normalized_parent,
                similarity=hit.similarity,
                matched_by=list(hit.matched_by),
            )
        )
    return results


def format_context_for_llm(evidences: Sequence[ParentDocumentEvidence]) -> str:
    """후보 음식점과 근거 리뷰(매칭 문장 + 원문)를 LLM 프롬프트 문자열로 직렬화합니다."""
    lines: list[str] = []
    for idx, ev in enumerate(evidences, start=1):
        lines.append(
            f"[후보 {idx}] restaurant_id={ev.restaurant_id} | "
            f"음식점명={ev.restaurant_name} | review_id={ev.review_id} | "
            f"유사도={ev.similarity:.4f} | 검색축={','.join(ev.matched_by)}"
        )
        lines.append(f"  - 매칭 문장: {ev.matched_sentence}")
        lines.append(f"  - 리뷰 원문: {ev.parent_review_text}")
    return "\n".join(lines)


def validate_and_ground_recommendation(
    output: RecommendationOutput,
    evidences: Sequence[ParentDocumentEvidence],
) -> RecommendationOutput:
    """LLM 출력의 restaurant_id와 evidence_review_ids가 실제 컨텍스트에 존재하는지 검증합니다."""
    valid_by_restaurant: dict[str, list[ParentDocumentEvidence]] = {}
    for ev in evidences:
        valid_by_restaurant.setdefault(ev.restaurant_id, []).append(ev)

    if output.restaurant_id not in valid_by_restaurant:
        raise ValueError(
            f"LLM이 후보 목록에 없는 restaurant_id를 반환했습니다: {output.restaurant_id}"
        )

    matched_evidences = valid_by_restaurant[output.restaurant_id]
    allowed_review_ids = {ev.review_id for ev in matched_evidences}
    grounded_ids = list(
        dict.fromkeys(
            rid for rid in output.evidence_review_ids if rid in allowed_review_ids
        )
    )
    if not grounded_ids:
        grounded_ids = list(dict.fromkeys(ev.review_id for ev in matched_evidences))

    canonical_name = matched_evidences[0].restaurant_name or output.restaurant_name
    return RecommendationOutput(
        restaurant_id=output.restaurant_id,
        restaurant_name=canonical_name,
        reason=output.reason.strip(),
        evidence_review_ids=grounded_ids,
    )


class LLMRestaurantRecommender:
    """OpenAI Structured Outputs 기반 최종 음식점 추천기."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        api_key: str | None = None,
        timeout_seconds: float | None = None,
        client: Any | None = None,
    ) -> None:
        self.model_name = (
            model_name
            or os.getenv("LLM_MODEL")
            or os.getenv("OPENAI_MODEL")
            or DEFAULT_LLM_MODEL
        )
        self._api_key = api_key
        self._timeout = timeout_seconds or float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            api_key = self._api_key or os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise RuntimeError("OPENAI_API_KEY 환경변수가 설정되어 있지 않습니다.")
            self._client = OpenAI(api_key=api_key, timeout=self._timeout)
        return self._client

    def recommend(
        self,
        raw_query: str,
        evidences: Sequence[ParentDocumentEvidence],
    ) -> RecommendationOutput:
        """사용자 원문 질문과 Parent Document 컨텍스트로 최종 1개 음식점을 추천합니다."""
        if not evidences:
            raise ValueError("추천할 후보 리뷰 컨텍스트가 비어 있습니다.")

        user_prompt = (
            f"사용자 질문(raw_query): {raw_query.strip()}\n\n"
            f"검색된 후보 리뷰 컨텍스트 (총 {len(evidences)}건):\n"
            f"{format_context_for_llm(evidences)}\n\n"
            "위 후보 중에서 사용자 질문에 가장 적합한 음식점 1곳을 선택하고, "
            "restaurant_id, restaurant_name, reason, evidence_review_ids를 반환하세요."
        )

        client = self._get_client()
        completion = client.beta.chat.completions.parse(
            model=self.model_name,
            temperature=0.0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format=RecommendationOutput,
        )
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise RuntimeError("LLM Structured Output 파싱 결과가 비어 있습니다.")

        return validate_and_ground_recommendation(parsed, evidences)
