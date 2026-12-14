"""검색 API 요청·응답 모델.

내부 검색용 모델(PlaceSearchDocument 등)은 rag/documents.py에 있다.

담당: 공동 (바꾸기 전 합의)
참고 강의: Day31 app/schemas/rag.py
"""

from typing import Annotated

from pydantic import BaseModel, StringConstraints

Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)]


class SearchRequest(BaseModel):
    query: Query


class SearchResponse(BaseModel):
    results: list[dict] = []    # 나중에 SearchResult 모델로 교체
