"""대시보드 응답 조립.

- 카드별 계산은 services/dashboard/에 있고, 여기서는 불러서 하나로 묶기만 한다.

담당: API·UI
"""

from app.schemas.dashboard import DashboardResponse
from app.services.dashboard.keywords import build_sentiment, build_word_cloud, load_keyword_counts
from app.services.dashboard.reviews import load_display_reviews

def build_dashboard(place: dict) -> DashboardResponse:
    place_id = place["place_id"]                # places.py가 넘겨준 매장 정보에서 ID 꺼내기
    one_liner = place.pop("one_liner")
    review_count = place.pop("review_count", None)
    photo_ratio = place.pop("photo_ratio", None)
    keywords = load_keyword_counts(place_id)    # 키워드 집계는 한 번만 조회해서

    return DashboardResponse(
        place=place,
        one_liner=one_liner,
        review_count=review_count,
        photo_ratio=photo_ratio,
        reviews=load_display_reviews(place_id),          # 카드 1: 리뷰 20건
        word_cloud=build_word_cloud(keywords),              # 카드 2: 워드클라우드 (집계 재사용)
        sentiment=build_sentiment(place_id, keywords),      # 카드 3: 감성 (집계 재사용)
    )