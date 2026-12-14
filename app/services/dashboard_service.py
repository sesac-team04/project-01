"""대시보드 데이터 조립.

- 매장 리뷰를 DB에서 읽고, 분석 함수로 골라 응답 모양으로 만든다.

담당: API·UI
"""

import pandas as pd
from sqlalchemy import text

from app.analysis.review_diversity import select_diverse_reviews
from app.schemas.api import Review
from data.sql.db import get_engine

REVIEWS_QUERY = text("""
                     SELECT review_key, review_text, visit_date
                     FROM naver.reviews
                     WHERE place_id = :place_id
                     """)

def load_display_reviews(place_id: str, limit: int=20) -> list[Review]:
    with get_engine().connect() as connection:
        rows = connection.execute(REVIEWS_QUERY, {"place_id": place_id}).mappings().all()
    frame = pd.DataFrame([dict(row) for row in rows], columns=["review_key", "review_text", "visit_date"])
    selected = select_diverse_reviews(frame, limit=limit)
    return [
        Review(
            review_key=row.review_key,
            text=row.review_text,
            visit_date=None if pd.isna(row.visit_date) else row.visit_date
        )
        for row in selected.itertuples(index=False)
    ]