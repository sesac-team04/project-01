from typing import Annotated
from pydantic import BaseModel, StringConstraints

Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)]


class SearchRequest(BaseModel):
    query: Query

class SearchResponse(BaseModel):
    results: list[dict] = []    # 나중에 SearchResult 모델로 교체

# -------------------------------------------------------------------------

class DashboardResponse(BaseModel):
    place: dict     # 나중에 Place 모델로 교체

# -------------------------------------------------------------------------

class Mention(BaseModel):
    keyword: str
    review_count: int

class QueryInsightsRequest(BaseModel):
    query: Query

class QueryInsightsResponse(BaseModel):
    mention: Mention | None = None     # order_guide는 다음 단계에서 추가