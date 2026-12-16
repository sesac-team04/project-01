"""Parent Document 방식(문장/리뷰 검색 + 원문·메뉴 보강) LLM 추천기 (YIJ-38).

docs/api-spec.md "검색 내부 흐름 4단계" 규격을 따릅니다:
- 검색된 후보 리뷰(최대 8건)와 후보 매장의 메뉴·가격(naver.menus)을 LLM에 함께 전달합니다.
- 모델명은 환경변수(LLM_MODEL -> OPENAI_MODEL)에서 읽습니다.
- 출력 형식: {"place_id": str, "reason": str, "evidence": [{"review_key": str, "quote": str}]}
- 근거가 부족하거나, 환각(후보에 없는 ID / 원문에 없는 quote)이 걸려 유효 근거가 0건이면 None(null)을 반환합니다.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field

from app.rag.dual_retriever import RetrievedEvidence

#시스템 프롬프트
SYSTEM_PROMPT = """당신은 신촌·홍대 지역 음식점 추천 전문가입니다.
사용자의 원본 질문(raw_query)과 검색된 후보 음식점의 리뷰 수·메뉴·가격 및 리뷰 컨텍스트(최대 8건)를 비교해,
사용자 조건에 가장 적합한 단 1개의 음식점을 선정하고 "내 질문에 맞을까?" 카드용 근거를 작성하세요.

반드시 지켜야 할 규칙:
1. 제공된 후보 목록에 있는 place_id와 review_key만 사용하세요. 절대 ID를 지어내지 마세요.
2. reason은 조건별 판정(✓/✕ 목록) 대신, 이 매장이 질문에 맞는 점을 자연스러운 한국어 2-3문장으로 작성하세요.
3. 질문에 나온 조건 중 리뷰·메뉴·리뷰 수에 실제 근거가 있는 것만 다루세요. 근거 없는 조건은 절대 추측하거나 지어내지 마세요.
4. 질문에 가격 조건이 없으면 가격 얘기를 하지 마세요. 가격을 언급할 때는 반드시 제공된 [후보 매장 정보]의 메뉴·가격만 사용하세요 (리뷰만 보고 가격을 추정하지 마세요).
5. 질문에 리뷰 수 조건(예: 리뷰 많은, 리뷰 100개 이상, 후기 많은)이 있을 때는 [후보 매장 정보]의 리뷰 수를 우선 비교해 적합한 매장을 고르고 근거에 반영하세요. 질문에 리뷰 수 조건이 없으면 리뷰 수를 억지로 언급하지 마세요.
6. evidence에는 최종 선택한 place_id에 속한 리뷰 중 근거가 된 review_key와 quote를 1건 이상 담으세요.
7. quote는 반드시 해당 review_key의 [리뷰 원문]에서 글자 그대로(띄어쓰기 포함) 발췌한 실제 구절이어야 합니다. 요약하거나 문장을 바꾸지 마세요.
8. 제공된 리뷰와 매장 정보가 사용자 질문의 핵심 조건을 뒷받침하지 못하면 억지로 추천하지 말고 can_recommend=false로 추천을 보류하세요.
"""


class PlaceMenuItem(BaseModel):
    """후보 매장의 메뉴·가격 정보 (naver.menus)."""

    menu_name: str
    price: int | None = None
    price_raw: str = ""


class ParentDocumentEvidence(BaseModel):
    """검색 히트에 부모 리뷰 원문을 결합한 LLM 컨텍스트 단위."""

    restaurant_id: str
    restaurant_name: str = ""
    id: str
    review_id: str
    matched_sentence: str
    parent_review_text: str
    full_review_text: str = ""
    similarity: float
    matched_by: list[str] = Field(default_factory=list)


class EvidenceQuote(BaseModel):
    """추천 이유를 뒷받침하는 개별 리뷰 원문 인용 (docs/api-spec.md)."""

    review_key: str = Field(..., min_length=1)
    quote: str = Field(..., min_length=1)


class RecommendationOutput(BaseModel):
    """검색 모듈 최종 내부 반환 스키마 (docs/api-spec.md 검색 내부 흐름 4단계)."""

    place_id: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    evidence: list[EvidenceQuote] = Field(..., min_length=1)


class LLMRecommendationDecision(BaseModel):
    """OpenAI Structured Outputs 파싱용 내부 의사결정 스키마 (추천 보류 지원)."""

    can_recommend: bool = Field(
        ...,
        description="제공된 리뷰·메뉴가 사용자 질문에 충분한 근거가 되면 true, 근거가 부족해 추천을 보류하면 false",
    )
    place_id: str | None = Field(default=None)
    reason: str | None = Field(default=None)
    evidence: list[EvidenceQuote] = Field(default_factory=list)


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

    with connection_factory() as conn, conn.cursor() as cur:
        cur.execute(sql, (unique_ids,))
        rows = cur.fetchall()

    return {str(row[0]): str(row[1]) for row in rows}


def fetch_place_review_counts(
    connection_factory: Callable[[], Any],
    place_ids: Sequence[str],
) -> dict[str, int]:
    """후보 매장(place_id)별 수집 리뷰 수(naver.restaurants.collected_review_count)를 배치 조회합니다."""
    unique_ids = list(dict.fromkeys(pid for pid in place_ids if pid))
    if not unique_ids:
        return {}

    sql = """
        SELECT place_id, COALESCE(collected_review_count, 0)
        FROM naver.restaurants
        WHERE place_id = ANY(%s)
    """.strip()

    with connection_factory() as conn, conn.cursor() as cur:
        cur.execute(sql, (unique_ids,))
        rows = cur.fetchall()

    return {str(row[0]): int(row[1]) for row in rows}


def format_review_count_label(count: int) -> str:
    """수집 상한(500건)을 고려해 리뷰 수 표시 문구를 반환합니다 (docs/api-spec.md 기준)."""
    if count >= 500:
        return "500개 이상"
    return f"{count:,}개"


def fetch_place_menus(
    connection_factory: Callable[[], Any],
    place_ids: Sequence[str],
    *,
    max_menus_per_place: int = 12,
) -> dict[str, list[PlaceMenuItem]]:
    """후보 매장(place_id)별 대표 메뉴·가격을 naver.menus에서 배치 조회합니다."""
    unique_ids = list(dict.fromkeys(pid for pid in place_ids if pid))
    if not unique_ids or max_menus_per_place <= 0:
        return {}

    sql = """
        SELECT place_id, menu_name, price, COALESCE(price_raw, '')
        FROM naver.menus
        WHERE place_id = ANY(%s)
          AND menu_name IS NOT NULL
          AND btrim(menu_name) <> ''
        ORDER BY place_id, (price IS NULL), price ASC NULLS LAST, menu_id ASC
    """.strip()

    with connection_factory() as conn, conn.cursor() as cur:
        cur.execute(sql, (unique_ids,))
        rows = cur.fetchall()

    grouped: dict[str, list[PlaceMenuItem]] = {}
    seen_names: dict[str, set[str]] = {}
    for pid, menu_name, price, price_raw in rows:
        pid_str = str(pid)
        name_clean = str(menu_name).strip()
        if not name_clean:
            continue
        bucket = grouped.setdefault(pid_str, [])
        if len(bucket) >= max_menus_per_place:
            continue
        seen = seen_names.setdefault(pid_str, set())
        if name_clean in seen:
            continue
        seen.add(name_clean)
        bucket.append(
            PlaceMenuItem(
                menu_name=name_clean,
                price=int(price) if price is not None else None,
                price_raw=str(price_raw or "").strip(),
            )
        )

    return grouped


def build_parent_document_evidences(
    hits: Sequence[RetrievedEvidence],
    parent_texts: Mapping[str, str],
    *,
    max_review_chars: int = 400,
) -> list[ParentDocumentEvidence]:
    """검색 히트에 부모 리뷰 원문을 결합합니다."""
    results: list[ParentDocumentEvidence] = []
    for hit in hits:
        raw_parent = (parent_texts.get(hit.review_id) or hit.text).strip()
        normalized_full = " ".join(raw_parent.split())
        truncated_parent = normalized_full
        if len(truncated_parent) > max_review_chars:
            truncated_parent = truncated_parent[: max_review_chars - 3].rstrip() + "..."
        results.append(
            ParentDocumentEvidence(
                restaurant_id=hit.restaurant_id,
                restaurant_name=hit.restaurant_name,
                id=hit.id,
                review_id=hit.review_id,
                matched_sentence=hit.text,
                parent_review_text=truncated_parent,
                full_review_text=normalized_full,
                similarity=hit.similarity,
                matched_by=list(hit.matched_by),
            )
        )
    return results

def format_context_for_llm(
    evidences: Sequence[ParentDocumentEvidence],
    menus_by_place: Mapping[str, Sequence[PlaceMenuItem]] | None = None,
    review_counts_by_place: Mapping[str, int] | None = None,
) -> str:
    """후보 매장의 리뷰 수·메뉴·가격과 근거 리뷰(매칭 문장 + 원문)를 LLM 프롬프트 문자열로 직렬화합니다."""
    lines: list[str] = []

    if menus_by_place or review_counts_by_place:
        seen_places: list[tuple[str, str]] = []
        seen_ids: set[str] = set()
        for ev in evidences:
            if ev.restaurant_id not in seen_ids:
                seen_ids.add(ev.restaurant_id)
                seen_places.append((ev.restaurant_id, ev.restaurant_name))

        lines.append("[후보 매장 정보]")
        for pid, pname in seen_places:
            parts: list[str] = []
            if review_counts_by_place is not None and pid in review_counts_by_place:
                parts.append(
                    f"리뷰 수: {format_review_count_label(review_counts_by_place[pid])}"
                )
            if menus_by_place is not None:
                items = menus_by_place.get(pid) or []
                if not items:
                    parts.append("메뉴·가격: 등록된 정보 없음")
                else:
                    formatted_items = []
                    for item in items:
                        if item.price is not None:
                            formatted_items.append(f"{item.menu_name} {item.price:,}원")
                        elif item.price_raw:
                            formatted_items.append(
                                f"{item.menu_name} ({item.price_raw})"
                            )
                        else:
                            formatted_items.append(item.menu_name)
                    parts.append("메뉴·가격: " + ", ".join(formatted_items))
            lines.append(f"- place_id={pid} ({pname}) | " + " | ".join(parts))
        lines.append("")

    lines.append("[검색된 후보 리뷰]")
    for idx, ev in enumerate(evidences, start=1):
        lines.append(
            f"[후보 {idx}] place_id={ev.restaurant_id} | "
            f"음식점명={ev.restaurant_name} | review_key={ev.review_id} | "
            f"유사도={ev.similarity:.4f} | 검색축={','.join(ev.matched_by)}"
        )
        lines.append(f"  - 매칭 문장: {ev.matched_sentence}")
        lines.append(f"  - 리뷰 원문: {ev.parent_review_text}")
    return "\n".join(lines)


def _strip_whitespace(value: str) -> str:
    return "".join(value.split())


def is_quote_in_review(quote: str, review_text: str) -> bool:
    """quote가 review_text 원문에 글자 그대로 존재하는지(공백 무시) 확인합니다."""
    q_compact = _strip_whitespace(quote)
    r_compact = _strip_whitespace(review_text)
    if not q_compact or not r_compact:
        return False
    return q_compact in r_compact


def validate_and_ground_recommendation(
    decision: LLMRecommendationDecision | RecommendationOutput,
    evidences: Sequence[ParentDocumentEvidence],
) -> RecommendationOutput | None:
    """LLM 출력의 place_id, review_key, quote 원문 일치 여부를 검증합니다.

    - 추천 보류(can_recommend=False)이거나, 후보에 없는 place_id이거나,
      원문 검증을 통과한 근거(evidence)가 하나도 남지 않으면 None을 반환합니다.
    """
    if isinstance(decision, LLMRecommendationDecision):
        if not decision.can_recommend:
            return None
        place_id = (decision.place_id or "").strip()
        reason = (decision.reason or "").strip()
        raw_evidence = decision.evidence
    else:
        place_id = decision.place_id.strip()
        reason = decision.reason.strip()
        raw_evidence = decision.evidence

    if not place_id or not reason:
        return None

    valid_by_place: dict[str, dict[str, list[str]]] = {}
    for ev in evidences:
        review_map = valid_by_place.setdefault(ev.restaurant_id, {})
        texts = review_map.setdefault(ev.review_id, [])
        if ev.full_review_text:
            texts.append(ev.full_review_text)
        if ev.parent_review_text:
            texts.append(ev.parent_review_text)
        if ev.matched_sentence:
            texts.append(ev.matched_sentence)

    if place_id not in valid_by_place:
        return None

    allowed_reviews = valid_by_place[place_id]
    grounded_evidence: list[EvidenceQuote] = []
    seen_pairs: set[tuple[str, str]] = set()

    for item in raw_evidence:
        rkey = item.review_key.strip()
        quote = item.quote.strip()
        if not rkey or not quote or rkey not in allowed_reviews:
            continue
        if not any(is_quote_in_review(quote, text) for text in allowed_reviews[rkey]):
            continue
        dedup_key = (rkey, _strip_whitespace(quote))
        if dedup_key in seen_pairs:
            continue
        seen_pairs.add(dedup_key)
        grounded_evidence.append(EvidenceQuote(review_key=rkey, quote=quote))

    if not grounded_evidence:
        return None

    return RecommendationOutput(
        place_id=place_id,
        reason=reason,
        evidence=grounded_evidence,
    )


class LLMRestaurantRecommender:
    """OpenAI Structured Outputs 기반 최종 음식점 추천기 (docs/api-spec.md 4단계)."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        api_key: str | None = None,
        timeout_seconds: float | None = None,
        client: Any | None = None,
    ) -> None:
        self.model_name = (
            (model_name or "").strip()
            or os.getenv("LLM_MODEL", "").strip()
            or os.getenv("OPENAI_MODEL", "").strip()
        )
        if not self.model_name:
            raise RuntimeError("LLM_MODEL 또는 OPENAI_MODEL 환경변수를 설정해 주세요.")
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
        *,
        menus_by_place: Mapping[str, Sequence[PlaceMenuItem]] | None = None,
        review_counts_by_place: Mapping[str, int] | None = None,
    ) -> RecommendationOutput | None:
        """사용자 원문 질문과 Parent Document·메뉴·리뷰 수 컨텍스트로 최종 1개 음식점을 추천합니다.

        후보가 비어 있거나 근거가 부족하면 None(null)을 반환합니다.
        """
        if not evidences:
            return None

        user_prompt = (
            f"사용자 질문(raw_query): {raw_query.strip()}\n\n"
            f"{format_context_for_llm(evidences, menus_by_place=menus_by_place, review_counts_by_place=review_counts_by_place)}\n\n"
            "위 후보 중에서 사용자 질문에 가장 적합한 음식점 1곳을 선택해 "
            "place_id, reason, evidence(review_key, quote)를 반환하세요. "
            "근거가 부족하면 can_recommend=false로 추천을 보류하세요."
        )

        client = self._get_client()
        sampling = {"temperature": 0.0} if self.model_name.startswith("gpt-4o") else {}
        completion = client.beta.chat.completions.parse(
            model=self.model_name,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format=LLMRecommendationDecision, **sampling
        )
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            return None

        return validate_and_ground_recommendation(parsed, evidences)
