"""선택한 음식점의 월별 리뷰 날짜 몰림 분석 API."""

from fastapi import APIRouter, HTTPException

from app.analysis.monthly_review_spikes import (
    RestaurantNotFoundError,
    analyze_monthly_review_spikes_for_place,
)

router = APIRouter()


@router.get("/api/analytics/monthly-review-spikes/{place_id}")
def read_monthly_review_spikes(place_id: str) -> dict:
    """Return monthly review spike analysis for the selected restaurant only."""
    try:
        return analyze_monthly_review_spikes_for_place(place_id)
    except RestaurantNotFoundError:
        raise HTTPException(status_code=404, detail="매장을 찾지 못했어요.") from None
