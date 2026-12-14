"""대시보드 워드클라우드와 감성 분석 카드.

- review_sentiments.keywords를 매장별로 펼쳐 단어별 칭찬·불만 건수를 센다.

담당: API·UI
"""

from sqlalchemy import text

from app.analysis.hf_sentiment import MODEL_ID          # 감성 모델 이름 (민경님)
from app.db.sentiment_repository import get_place_sentiment  # 감성 건수 집계
from app.schemas.dashboard import KeywordCount, Sentiment, WordCloudItem  # 돌려줄 모양
from data.sql.db import get_engine                       # DB 연결

# SQL: 매장 키워드를 단어별로 세기
KEYWORD_QUERY = text("""
                     SELECT k AS word,
                            COUNT(DISTINCT s.review_key) AS mention_count,
                            COUNT(DISTINCT s.review_key) FILTER (WHERE s.sentiment_label = 'Positive') AS positive_count,
                         COUNT(DISTINCT s.review_key) FILTER (WHERE s.sentiment_label = 'Negative') AS negative_count,
                         (ARRAY_AGG(s.review_key ORDER BY s.positive_probability DESC)
                             FILTER (WHERE s.sentiment_label = 'Positive'))[1] AS positive_review_key,
           (ARRAY_AGG(s.review_key ORDER BY s.negative_probability DESC)
               FILTER (WHERE s.sentiment_label = 'Negative'))[1] AS negative_review_key
                     FROM naver.review_sentiments s, UNNEST(s.keywords) AS k
                     WHERE s.place_id = :place_id AND s.status = 'completed'
                     GROUP BY k
                     """)

def load_keyword_counts(place_id: str) -> list[dict]:
    with get_engine().connect() as connection:
        rows = connection.execute(KEYWORD_QUERY, {"place_id": place_id}).mappings().all()
    return [dict(row) for row in rows]

def build_word_cloud(keywords: list[dict], limit: int = 30) -> list[WordCloudItem]:
    top = sorted(keywords, key=lambda k: (-k["mention_count"], k["word"]))[:limit]
    return [WordCloudItem(**k) for k in top]

def top_keywords(keywords: list[dict], count_field: str, limit: int = 6) -> list[KeywordCount]:
    picked = [k for k in keywords if k[count_field] > 0]
    picked.sort(key=lambda k: (-k[count_field], k["word"]))
    return [KeywordCount(keyword=k["word"], count=k[count_field]) for k in picked[:limit]]

def build_sentiment(place_id: str, keywords: list[dict]) -> Sentiment | None:
    row = get_place_sentiment(place_id)
    if row is None or row["analyzed_review_count"] == 0:
        return None
    return Sentiment(
        positive_count=row["positive_count"],
        neutral_count=row["neutral_count"],
        negative_count=row["negative_count"],
        model=MODEL_ID,
        praise=top_keywords(keywords, "positive_count"),
        complaints=top_keywords(keywords, "negative_count"),
    )