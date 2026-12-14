"""역할: 모델 추론 배치·실패 재처리를 조정하고 음식점별 비율과 Largest Remainder 정수 비율을 계산한다."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.analysis.hf_sentiment import SentimentClassifier, get_classifier


def largest_remainder(counts: dict[str, int]) -> dict[str, int] | None:
    """Return deterministic integer percentages summing to 100, or None at zero."""
    total = sum(counts.values())
    if total == 0:
        return None
    order = ("positive", "neutral", "negative")
    floors: dict[str, int] = {}
    remainders: dict[str, float] = {}
    for label in order:
        exact = counts.get(label, 0) * 100 / total
        floors[label] = int(exact)
        remainders[label] = exact - floors[label]
    remaining = 100 - sum(floors.values())
    # Stable tie break: positive, then neutral, then negative.
    ranked = sorted(order, key=lambda label: (-remainders[label], order.index(label)))
    for label in ranked[:remaining]:
        floors[label] += 1
    return floors


def aggregate_place(place: dict[str, Any]) -> dict[str, Any]:
    total = int(place["positive_count"] + place["neutral_count"] + place["negative_count"])
    denom = int(place["analyzed_review_count"])
    counts = {"positive": int(place["positive_count"]),
              "neutral": int(place["neutral_count"]), "negative": int(place["negative_count"])}
    precise = ({key: counts[key] * 100 / denom for key in counts} if denom else None)
    return {
        "place_id": place["place_id"], "place_name": place["place_name"],
        "total_review_count": int(place["total_review_count"]),
        "analyzed_review_count": denom, "empty_review_count": int(place["empty_review_count"]),
        "failed_review_count": int(place["failed_review_count"]),
        "positive_count": counts["positive"], "neutral_count": counts["neutral"],
        "negative_count": counts["negative"], "positive_percentage": precise["positive"] if precise else None,
        "neutral_percentage": precise["neutral"] if precise else None,
        "negative_percentage": precise["negative"] if precise else None,
        "display_percentages": largest_remainder(counts),
    }


def analyze_pending_reviews(*, limit: int | None = None, batch_size: int = 32,
                            classifier: SentimentClassifier | None = None) -> dict[str, int]:
    """Stream pending PostgreSQL reviews; limit is intended for small verification runs."""
    from app.db.sentiment_repository import iter_pending_reviews, save_results

    model = classifier or get_classifier()
    stats = {"succeeded": 0, "failed": 0, "skipped_empty": 0}
    for batch in iter_pending_reviews(batch_size=batch_size, limit=limit):
        results: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        try:
            predictions = model.predict_batch(row["review_text"] for row in batch)
            results = [dict(row, **prediction) for row, prediction in zip(batch, predictions, strict=True)]
        except Exception:
            # Isolate a bad input or transient per-item failure so other reviews proceed.
            for row in batch:
                try:
                    prediction = model.predict_batch([row["review_text"]])[0]
                    results.append(dict(row, **prediction))
                except Exception as exc:
                    failures.append({**row, "error": f"{type(exc).__name__}: {exc}"})
        save_results(results, failures)
        stats["succeeded"] += len(results)
        stats["failed"] += len(failures)
    return stats
