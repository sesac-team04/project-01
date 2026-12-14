"""FastAPI 앱 진입점.

- Lifespan에서 core/runtime.py로 DB·E5·Reranker를 한 번 조립한다.
- api/의 라우터를 등록한다.
- 요청마다 Request ID를 붙인다.
- Hugging Face 감성 집계 조회 API를 제공한다.

담당: API·UI
"""


from fastapi import FastAPI, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from data.sql.db import get_engine
from app.db.sentiment_repository import get_place_sentiment
from app.analysis.monthly_review_spikes import (
    RestaurantNotFoundError,
    analyze_monthly_review_spikes_for_place,
)
from app.services.hf_sentiment_service import aggregate_place
from app.schemas.sentiment import PlaceSentimentSummary

from typing import Annotated
from pydantic import BaseModel, StringConstraints


app = FastAPI()

# 헬스체크

@app.get("/health") # 현재 DB만
def health(response: Response):
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
    except (SQLAlchemyError, RuntimeError, ValueError):
        response.status_code = 503
        return {"status": "not_ready", "checks": {"database": False}}
    return {"status": "ready", "checks": {"database": True}}


# 사용자 쿼리 입력 검사

class SearchRequest(BaseModel):

    query: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=5, max_length=200),
    ]

@app.post("/api/v1/search")
def search(request: SearchRequest):
    return {"query": request.query}


# 대시보드에 보여지는 값들

@app.get("/api/v1/places/{place_id}/dashboard")
def read_place_dashboard(place_id: str):
    """예시값: 33525384"""
    query = text("""
                 SELECT place_id,
                        place_name AS name,
                        category_name AS category,
                        COALESCE(road_address, lot_address) AS address
                 FROM naver.restaurants
                 WHERE place_id = :place_id
                 """)
    with get_engine().connect() as connection:
        place = connection.execute(
            query, {"place_id": place_id}
        ).mappings().one_or_none()
    if place is None:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.")
    return {"place": dict(place)}


@app.get("/api/v1/places/{place_id}/sentiment", response_model=PlaceSentimentSummary)
def read_place_sentiment(place_id: str):
    """Return model-based review sentiment counts and place-local percentages."""
    row = get_place_sentiment(place_id)
    if row is None:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.")
    return aggregate_place(row)


@app.get("/api/analytics/monthly-review-spikes/{place_id}")
def read_monthly_review_spikes(place_id: str):
    """Return monthly review spike analysis for the selected restaurant only."""
    try:
        return analyze_monthly_review_spikes_for_place(place_id)
    except RestaurantNotFoundError:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.") from None
