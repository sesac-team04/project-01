"""대시보드 응답 조립.

- 카드별 계산은 services/dashboard/에 있고, 여기서는 불러서 하나로 묶기만 한다.

담당: API·UI
"""

from app.schemas.dashboard import DashboardResponse
from app.services.dashboard.keywords import build_sentiment, build_word_cloud, load_keyword_counts
from app.services.dashboard.reviews import load_display_reviews


def build_dashboard(place: dict) -> DashboardResponse:
    place_id = place["place_id"]
    keywords = load_keyword_counts(place_id)
    return DashboardResponse(
        place=place,
        reviews=load_display_reviews(place_id),
        word_cloud=build_word_cloud(keywords),
        sentiment=build_sentiment(place_id, keywords),
    )
