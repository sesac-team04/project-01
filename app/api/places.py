"""매장 단위 라우터.

- GET  /api/v1/places/{place_id}/dashboard
- POST /api/v1/places/{place_id}/query-insights
"""

from fastapi import APIRouter
from app.schemas.api import DashboardResponse, QueryInsightsRequest, QueryInsightsResponse

router = APIRouter(prefix="/api/v1/places")

@router.get("/{place_id}/dashboard", response_model=DashboardResponse)
def dashboard(place_id: str):
    return DashboardResponse(place={"place_id": place_id})

@router.post("/{place_id}/query-insights", response_model=QueryInsightsResponse)
def query_insights(place_id: str, request: QueryInsightsRequest):
    return QueryInsightsResponse(mention=None)