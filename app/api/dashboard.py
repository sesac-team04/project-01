"""음식점 대시보드와 감성 집계 조회 API."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app.db.sentiment_repository import get_place_sentiment
from app.schemas.sentiment import PlaceSentimentSummary
from app.services.hf_sentiment_service import aggregate_place
from data.sql.db import get_engine

router = APIRouter()


@router.get("/api/v1/places/{place_id}/dashboard")
def read_place_dashboard(place_id: str) -> dict:
    """Return the selected restaurant's dashboard fields."""
    query = text("""
        SELECT place_id,
               place_name AS name,
               category_name AS category,
               COALESCE(road_address, lot_address) AS address
        FROM naver.restaurants
        WHERE place_id = :place_id
    """)
    with get_engine().connect() as connection:
        place = connection.execute(query, {"place_id": place_id}).mappings().one_or_none()
    if place is None:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.")
    return {"place": dict(place)}


@router.get("/api/v1/places/{place_id}/sentiment", response_model=PlaceSentimentSummary)
def read_place_sentiment(place_id: str) -> dict:
    """Return model-based review sentiment counts and place-local percentages."""
    row = get_place_sentiment(place_id)
    if row is None:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.")
    return aggregate_place(row)
