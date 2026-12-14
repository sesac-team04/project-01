"""역할: 리뷰별 8개 감성 출력 필드와 음식점별 집계 API 응답 형식을 검증한다."""

from pydantic import BaseModel, ConfigDict, Field


class ReviewSentimentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    place_id: str
    place_name: str
    review_key: str
    review_text: str
    sentiment_label: str
    negative_probability: float = Field(ge=0, le=1)
    positive_probability: float = Field(ge=0, le=1)
    neutral_probability: float = Field(ge=0, le=1)


class PlaceSentimentSummary(BaseModel):
    place_id: str
    place_name: str | None
    total_review_count: int
    analyzed_review_count: int
    empty_review_count: int
    failed_review_count: int
    positive_count: int
    neutral_count: int
    negative_count: int
    positive_percentage: float | None
    neutral_percentage: float | None
    negative_percentage: float | None
    display_percentages: dict[str, int] | None
