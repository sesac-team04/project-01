"""역할: PostgreSQL에서 미분석 리뷰를 청크 조회하고 감성 결과 및 실패 상태를 저장한다."""

from __future__ import annotations

import hashlib
from typing import Any, Iterator

from sqlalchemy import text

from data.sql.db import get_engine


def review_hash(review_text: str) -> str:
    return hashlib.md5(review_text.encode("utf-8"), usedforsecurity=False).hexdigest()


def iter_pending_reviews(batch_size: int = 64, limit: int | None = None) -> Iterator[list[dict[str, Any]]]:
    """Yield non-empty source reviews that lack a current successful result."""
    engine = get_engine()
    last_key = ""
    emitted = 0
    while limit is None or emitted < limit:
        size = batch_size if limit is None else min(batch_size, limit - emitted)
        query = text("""
            SELECT r.place_id, COALESCE(r.place_name, p.place_name, '') AS place_name,
                   r.review_key, r.review_text
            FROM naver.reviews r
            LEFT JOIN naver.restaurants p USING (place_id)
            LEFT JOIN naver.review_sentiments s ON s.review_key = r.review_key
            WHERE r.review_key > :last_key
              AND NULLIF(BTRIM(r.review_text), '') IS NOT NULL
              AND (s.review_key IS NULL OR s.status <> 'completed'
                   OR s.review_text_hash <> md5(r.review_text))
            ORDER BY r.review_key
            LIMIT :batch_size
        """)
        with engine.connect() as conn:
            rows = conn.execute(query, {"last_key": last_key, "batch_size": size}).mappings().all()
        if not rows:
            break
        batch = [dict(row) for row in rows]
        yield batch
        last_key = str(batch[-1]["review_key"])
        emitted += len(batch)


def save_results(results: list[dict[str, Any]], failures: list[dict[str, Any]] = ()) -> None:
    if not results and not failures:
        return
    engine = get_engine()
    statement = text("""
        INSERT INTO naver.review_sentiments
          (review_key, place_id, review_text_hash, sentiment_label,
           negative_probability, positive_probability, neutral_probability, status, error_message)
        VALUES (:review_key, :place_id, :review_text_hash, :sentiment_label,
                :negative_probability, :positive_probability, :neutral_probability, :status, :error_message)
        ON CONFLICT (review_key) DO UPDATE SET
          place_id = EXCLUDED.place_id, review_text_hash = EXCLUDED.review_text_hash,
          sentiment_label = EXCLUDED.sentiment_label,
          negative_probability = EXCLUDED.negative_probability,
          positive_probability = EXCLUDED.positive_probability,
          neutral_probability = EXCLUDED.neutral_probability,
          status = EXCLUDED.status, error_message = EXCLUDED.error_message,
          updated_at = now()
    """)
    values = []
    for result in results:
        values.append({**result, "review_text_hash": review_hash(result["review_text"]), "status": "completed", "error_message": None})
    for failure in failures:
        values.append({**failure, "review_text_hash": review_hash(failure["review_text"]),
                       "sentiment_label": None, "negative_probability": None,
                       "positive_probability": None, "neutral_probability": None,
                       "status": "failed", "error_message": str(failure["error"])[:1000]})
    with engine.begin() as conn:
        conn.execute(statement, values)


def get_place_sentiment(place_id: str) -> dict[str, Any] | None:
    query = text("""
      SELECT p.place_id, p.place_name, COUNT(r.review_key) AS total_review_count,
             COUNT(s.review_key) FILTER (WHERE s.status = 'completed') AS analyzed_review_count,
             COUNT(s.review_key) FILTER (WHERE s.sentiment_label = 'Positive') AS positive_count,
             COUNT(s.review_key) FILTER (WHERE s.sentiment_label = 'Neutral') AS neutral_count,
             COUNT(s.review_key) FILTER (WHERE s.sentiment_label = 'Negative') AS negative_count,
             COUNT(s.review_key) FILTER (WHERE s.status = 'failed') AS failed_review_count,
             COUNT(r.review_key) FILTER (WHERE NULLIF(BTRIM(r.review_text), '') IS NULL) AS empty_review_count
      FROM naver.restaurants p
      LEFT JOIN naver.reviews r USING (place_id)
      LEFT JOIN naver.review_sentiments s ON s.review_key = r.review_key
      WHERE p.place_id = :place_id
      GROUP BY p.place_id, p.place_name
    """)
    with get_engine().connect() as conn:
        row = conn.execute(query, {"place_id": place_id}).mappings().first()
    return dict(row) if row else None
