"""매장 단위 라우터.

- GET  /api/v1/places/{place_id}/dashboard
- POST /api/v1/places/{place_id}/query-insights
"""

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app.schemas.dashboard import DashboardResponse, QueryInsightsRequest, QueryInsightsResponse
from app.services.dashboard_service import build_dashboard
from app.services.query_insights_service import build_mention
from data.sql.db import get_engine

router = APIRouter(prefix="/api/v1/places")

PLACE_QUERY = text("""
                   SELECT r.place_id,
                          r.place_name AS name,
                          r.category_name AS category,
                          r.one_liner,
                          stats.total_review_count AS review_count,
                          CAST(stats.photo_review_rate AS double precision) / 100 AS photo_ratio
                   FROM naver.restaurants AS r
                            LEFT JOIN naver.photo_review_rates AS stats
                                      ON stats.place_id = r.place_id
                   WHERE r.place_id = :place_id
                   """)

@router.get("/{place_id}/dashboard", response_model=DashboardResponse)
def dashboard(place_id: str):
    """예시값: 33525384"""
    with get_engine().connect() as connection:
        place = connection.execute(PLACE_QUERY, {"place_id": place_id}).mappings().one_or_none()
    if place is None:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.")
    return build_dashboard(dict(place))

@router.post("/{place_id}/query-insights", response_model=QueryInsightsResponse)
def query_insights(place_id: str, request: QueryInsightsRequest):
    with get_engine().connect() as connection:
        place = connection.execute(PLACE_QUERY, {"place_id": place_id}).mappings().one_or_none()
    if place is None:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.")
    return QueryInsightsResponse(mention=build_mention(place_id, request.query))