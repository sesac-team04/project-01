"""검색 API 요청·응답 모델 (docs/api-spec.md 기준).

내부 검색용 모델(PlaceSearchDocument 등)은 rag/documents.py에 있다.

담당: 공동 (바꾸기 전 합의)
참고 강의: Day31 app/schemas/rag.py
"""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Query = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)
]


class SearchRequest(BaseModel):
    query: Query


class SearchEvidenceItem(BaseModel):
    """추천 이유를 뒷받침하는 리뷰 원문 인용과 방문 날짜."""

    review_key: str = Field(..., description="근거 리뷰 ID (naver.reviews.review_key)")
    quote: str = Field(..., description="리뷰 원문에서 글자 그대로 발췌한 구절")
    visit_date: str | None = Field(
        default=None, description="방문 날짜 (YYYY-MM-DD 또는 null)"
    )


class SearchResultItem(BaseModel):
    """검색 추천 1위 매장 응답 단위."""

    place_id: str = Field(..., description="추천 매장 ID (naver.restaurants.place_id)")
    reason: str = Field(..., description="'내 질문에 맞을까?' 카드 본문 (2-3문장)")
    evidence: list[SearchEvidenceItem] = Field(
        default_factory=list, description="추천 이유를 뒷받침하는 리뷰 인용 목록"
    )


class SearchResponse(BaseModel):
    results: list[SearchResultItem] = Field(default_factory=list)
