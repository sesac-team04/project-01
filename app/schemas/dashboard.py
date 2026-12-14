"""리뷰 분석 대시보드 응답 모델.

담당: 공동 (바꾸기 전 합의)
참고 강의: Day31 app/schemas/rag.py
"""

from datetime import date
from pydantic import BaseModel
from app.schemas.search import Query

class Review(BaseModel):
    review_key: str
    text: str
    visit_date: date | None = None

class WordCloudItem(BaseModel):
    word: str
    mention_count: int
    positive_count: int
    negative_count: int
    positive_review_key: str | None = None
    negative_review_key: str | None = None

class KeywordCount(BaseModel):
    keyword: str
    count: int

class Sentiment(BaseModel):
    positive_count: int
    neutral_count: int
    negative_count: int
    model: str
    praise: list[KeywordCount] = []
    complaints: list[KeywordCount] = []

class OneLiner(BaseModel):
    text: str
    evidence_review_keys: list[str] = []

class DashboardResponse(BaseModel):
    place: dict     # 나중에 Place 모델로 교체
    one_liner: OneLiner | None = None
    review_count: int | None = None
    photo_ratio: float | None = None
    reviews: list[Review] = []
    word_cloud: list[WordCloudItem] = []
    sentiment: Sentiment | None = None

class Mention(BaseModel):
    keyword: str
    review_count: int

class QueryInsightsRequest(BaseModel):
    query: Query

class QueryInsightsResponse(BaseModel):
    mention: Mention | None = None